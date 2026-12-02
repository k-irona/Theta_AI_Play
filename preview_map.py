"""Draw the current timeline with the installed game's level-preview sprite mapping."""
from collections import defaultdict
from pathlib import Path
from PIL import Image, ImageDraw

SPRITES = dict(floor=0, wall=1, spike=2, ice=3, box=4, shadowbox=5, prism=6,
               buttongate=7, button=8, lock=9, key=10, fork=11, goal=12,
               collection=13, dark=14, player=15)


# Terrain is stamped first. Floor fixtures sit under loose objects and actors.
LAYERS = {"ice": 0, "fragile": 1, "spike": 2, "button": 3, "goal": 3,
          "entry": 3, "dark": 3, "key": 5, "fork": 5, "collection": 5,
          "box": 6, "shadowbox": 6, "prism": 6, "player": 7, "wall": 8}


class PreviewMap:
    def __init__(self, directory):
        self.sprites = {}
        symbols = ("·", "#", "^", "~", "B", "S", "<>", "G", "+", "L", "K", "Y", "*", "$", "D", "@")
        for name, i in SPRITES.items():
            path = Path(directory) / f"preview_atlas_{i}.png"
            if path.is_file():
                with Image.open(path) as image:
                    icon = image.convert("RGBA")
            else:
                icon = Image.new("RGBA",(32,32),"#334963" if name in ("floor","ice","wall") else "#62507b")
                pen = ImageDraw.Draw(icon)
                pen.rectangle((0,0,31,31),outline="#95adc5")
                if name == "wall":
                    pen.rectangle((0,0,31,31), fill="#a6adba")
                elif name != "floor":
                    pen.text((16,16),symbols[i],anchor="mm",fill="#fcf4df",font_size=23)
            self.sprites[name] = icon

    def render(self, timeline, width, height, is_world=False):
        image = Image.new("RGBA", (width, height))
        if not timeline:
            return image
        bounds = timeline["bounds"]
        cols, rows = bounds["width"], bounds["height"]
        left, top = bounds["min"]["x"], bounds["max"]["y"]
        entities = [e for e in timeline.get("entities", [])
                    if e.get("active") and not e.get("destroyed")]
        players = {e["id"]: e["position"] for e in entities if e["type"] == "player"}
        if is_world and players:
            focus = next((players[i] for i in timeline.get("active_player_ids", []) if i in players),
                         next(iter(players.values())))
            rows = min(rows, 11)
            cols = min(cols, max(1, round(rows * width / height)))
            left = min(max(left, focus["x"] - cols // 2), bounds["max"]["x"] - cols + 1)
            top = max(min(top, focus["y"] + rows // 2), bounds["min"]["y"] + rows - 1)

        scale = min(width / cols, height / rows)
        ox, oy = (width - cols * scale) / 2, (height - rows * scale) / 2
        draw = ImageDraw.Draw(image)
        cache = {}

        def stamp(kind, box, label=None):
            x, y, w, h = box
            key = (kind, w, h)
            if kind in self.sprites:
                if key not in cache:
                    cache[key] = self.sprites[kind].resize((w, h), Image.Resampling.NEAREST)
                image.alpha_composite(cache[key], (x, y))
                return
            draw.rectangle((x, y, x+w-1, y+h-1), fill="#654b7e", outline="#f4d98c")
            label = label or kind
            size = max(1, min(h*2//3, int(w*1.5/max(1, len(label)))))
            draw.text((x+w/2, y+h/2), label, anchor="mm", fill="white", font_size=size)

        surfaces = {}
        objects = defaultdict(list)
        for tile in timeline.get("terrain", []):
            if not tile.get("active"):
                continue
            pos = tile["position"]
            key = (pos["x"], pos["y"])
            kind = tile["type"]
            if tile.get("spike") or kind == "spike":
                surfaces[key] = "spike"
            elif surfaces.get(key) != "spike":
                surfaces[key] = "floor" if kind == "solid" else kind
            for flag in ("ice", "fragile", "goal"):
                if tile.get(flag) and flag != kind:
                    objects[key].append((flag, None))
        for entity in entities:
            pos = entity["position"]
            kind = entity["type"]
            if kind == "solid":
                kind = "wall"
            if kind == "box" and (entity.get("box") or {}).get("shadow"):
                kind = "shadowbox"
            if kind == "key" and (entity.get("key") or {}).get("is_fork"):
                kind = "fork"
            label = (entity.get("entry") or {}).get("linked_level") if kind == "entry" else None
            objects[pos["x"], pos["y"]].append((kind, label))

        for row in range(rows):
            y = round(oy + row * scale)
            h = max(1, round(oy + (row+1) * scale) - y)
            for col in range(cols):
                x = round(ox + col * scale)
                w = max(1, round(ox + (col+1) * scale) - x)
                key = (left + col, top - row)
                surface = surfaces.get(key)
                items = objects.get(key, [])
                box = (x, y, w, h)
                if surface:
                    stamp(surface, box)
                for kind, label in sorted(items, key=lambda item: LAYERS.get(item[0], 4)):
                    stamp(kind, box, label)
        return image
