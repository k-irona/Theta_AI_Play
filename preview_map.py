"""Draw the current timeline with the installed game's level-preview sprite mapping."""
from pathlib import Path
from PIL import Image, ImageDraw

SPRITES = dict(floor=0, wall=1, spike=2, ice=3, box=4, shadowbox=5, prism=6,
               buttongate=7, button=8, lock=9, key=10, fork=11, goal=12,
               collection=13, dark=14, player=15)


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
                pen.text((16,16),symbols[i],anchor="mm",fill="#fcf4df",font_size=23)
            self.sprites[name] = icon

    def render(self, timeline, width, height):
        im = Image.new("RGBA", (width,height))
        if not timeline:
            return im
        b = timeline["bounds"]
        scale = min(width/max(1,b["width"]),height/max(1,b["height"]))
        n = max(1,round(scale))
        ox = (width-b["width"]*scale)/2
        oy = (height-b["height"]*scale)/2
        icons = {k:v.resize((n,n),Image.Resampling.NEAREST) for k,v in self.sprites.items()}
        draw = ImageDraw.Draw(im)
        def tile(e, kind):
            pos=e["position"]
            x=round(ox+(pos["x"]-b["min"]["x"])*scale)
            y=round(oy+(b["max"]["y"]-pos["y"])*scale)
            if kind in icons:
                im.alpha_composite(icons[kind],(x,y))
            elif kind=="entry":
                draw.rectangle((x,y,x+n-1,y+n-1),fill="#71508c",outline="white")
                draw.line((x+n//2,y+n//4,x+n//2,y+3*n//4),fill="white")
            else:
                draw.ellipse((x,y,x+n-1,y+n-1),fill="#24324f",outline="#f8e1a2")
                if n>=12: draw.text((x+n//2,y+n//2),kind[:1].upper(),anchor="mm",fill="white")
        for e in timeline.get("terrain",[]):
            if e["active"]:
                tile(e,"wall" if e["solid"] else "spike" if e["spike"] else "ice" if e["ice"] else "floor")
                if e.get("goal"): tile(e,"goal")
        for e in sorted(timeline.get("entities",[]), key=lambda e:e["type"]=="player"):
            if not e["active"] or e["destroyed"] or e.get("hide_on_play"): continue
            k=e["type"]
            if k=="box" and (e.get("box") or {}).get("shadow"): k="shadowbox"
            if k=="key" and (e.get("key") or {}).get("is_fork"): k="fork"
            tile(e,k)
        return im
