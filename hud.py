"""Local spectator window for Theta TAS. The HUD only reads game state and journals."""
import re
import time
import win32event
import pywintypes
from freeze_snapshot import folder as freeze_folder
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime
import json
from queue import Empty, SimpleQueue
import threading
import tkinter as tk
from tkinter import font as tkfont
from PIL import Image, ImageTk, ImageOps
from preview_map import PreviewMap
from map_archive import MapArchive

from pathlib import Path
from command_feed import CommandFeed
from game_preview import GamePreview
from level_timers import LevelTimers
from player_info import PlayerInfo
from theta import Client, GameError

INK = "#253654"
PLUM = "#723656"
TEAL = "#145951"
INDIGO = "#393777"
OCHRE = "#714315"
SLATE = "#364961"


USER = ctypes.windll.user32
MODES = {"playing": "游玩中", "paused": "已暂停", "completed": "已通关",
         "transition": "切换场景", "dialog": "对话", "story": "剧情", "map": "地图"}
ACTIONS = dict(up="上移", down="下移", left="左移", right="右移", split="分裂",
               undo="撤销", redo="重做", retry="重试", confirm="确认", pause="暂停键",
               tab="切换时间线", shift="切换时间线", preview="预览", grid="网格")
RESULTS = {"applied": "已执行", "completed_level": "已通关", "transition": "场景切换",
           "scene_changed": "场景已切换", "waiting_for_input": "等待输入", "looping": "循环"}


HUD_TITLE = "茜塔与世界线悖论"


def window_title(port):
    return HUD_TITLE if port == 8765 else f"{HUD_TITLE} ({port})"


def position(root):
    class MonitorInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("screen", wintypes.RECT),
                    ("work", wintypes.RECT), ("flags", wintypes.DWORD)]
    rect = wintypes.RECT()
    hwnd = USER.FindWindowW(None, "Theta and Paralldox on Worldlines")
    monitor = USER.MonitorFromWindow(hwnd, 1)
    info = MonitorInfo()
    info.size = ctypes.sizeof(info)
    USER.GetMonitorInfoW(monitor, ctypes.byref(info))
    area = info.work
    width, height = 1920, 1080
    x = area.left + max(0, (area.right-area.left-width)//2)
    y = area.top + 10
    root.geometry(f"{width}x{height}{x:+d}{y:+d}")


def read_feed(folder):
    rows = []
    for path in sorted(folder.glob("*.jsonl"), reverse=True)[:40]:
        try:
            entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            action = entries[0]["request"]["action"]
            last = entries[-1]
            result = last.get("outcome", {"submit": "等待回执", "error": "失败"}.get(last["stage"], last["stage"]))
            rows.append((path.name, f"{ACTIONS.get(action, action)}  ·  {RESULTS.get(result, result)}"))
        except (OSError, ValueError, KeyError, IndexError):
            continue
    captions = []
    for path in sorted((folder / "captions").glob("*.json"), reverse=True)[:40]:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            role = record.get("role", "player")
            legacy = {"manager": "管理 → 玩家", "reply": "玩家 → 管理", "player": "玩家解说"}
            message = record["text"].removeprefix(f"〔{legacy.get(role)}〕")
            stamp = datetime.fromtimestamp(int(path.name.split("-")[0]) / 1e9).strftime("%H:%M:%S")
            captions.append((stamp, role, message))
        except (OSError, ValueError, KeyError):
            continue
    return rows, captions


def feed_text(rows):
    lines = []
    for name, message in rows:
        when = datetime.fromtimestamp(int(name.split("-")[0]) / 1e9)
        lines.append(f"{when:%H:%M:%S}  {message}")
    return "\n".join(lines)


def worker(port, output, stop, chat_log):
    commands = CommandFeed(chat_log)
    client = Client(port)
    player = PlayerInfo()
    local = Path(__file__).resolve().parent / "local"
    archive = MapArchive(local / "maps", PreviewMap(local / "assets" / "map"))
    cursor = 0
    live_path = freeze_folder(port) / "hud-live.json"
    previous = None
    last_scan = 0
    while not stop.is_set():
        try:
            stamp = live_path.stat().st_mtime_ns
        except FileNotFoundError:
            stamp = None
        if previous == stamp and time.monotonic() - last_scan < 1:
            stop.wait(.02)
            continue
        previous = stamp
        last_scan = time.monotonic()
        barrier = None
        binding = Path(__file__).with_name("runs") / f"hud-chat-{port}.json"
        try:
            current = Path(json.loads(binding.read_text(encoding="utf-8"))) if binding.exists() else None
            if current and current != commands.path:
                commands = CommandFeed(current)
        except (OSError, ValueError):
            pass
        try:
            live = None
            if stamp is not None:
                try:
                    candidate = json.loads(live_path.read_text(encoding="utf8"))
                    handle = win32event.OpenEvent(0x100000, False, candidate["event"])
                    handle.Close()
                    live = candidate
                except (FileNotFoundError, pywintypes.error):
                    pass
            if live:
                state = live["state"]
                state["thinking_frozen"] = live["frozen"]
                if live["barrier"]:
                    barrier = live["ticket"]
            else:
                state = client.api(f"state?after_event_id={cursor}")
            actions, captions = read_feed(client.log_dir / state["session_id"])
            try:
                archive.observe(state)
            except OSError:
                pass  # A read-only or full archive must not interrupt the live HUD.
            cursor = state["event_cursor"]
            output.put((state, actions, captions, player.read(client.log_dir / state["session_id"]), commands.read(), barrier))
        except (GameError, OSError, KeyError):
            cursor = 0
            output.put((None, [], [], ("—", "—"), commands.read(), barrier))
        stop.wait(.02)


class Feed(tk.Canvas):
    def __init__(self, parent, family, dialogue=False):
        super().__init__(parent, borderwidth=0, highlightthickness=0)
        self.dialogue = dialogue
        self.normal = tkfont.Font(root=self, family=family, size=11)
        self.bold = tkfont.Font(root=self, family=family, size=11, weight="bold")
        self.value = None
        self.area = (1, 1)
        self.offset = self.total = 0
        self.back = None
        self.bind("<MouseWheel>", lambda e: self.scroll(-e.delta / 120 * 45))
        self.bind("<Button-1>", lambda _: self.focus_set())
        self.bind("<Next>", lambda _: self.scroll(self.area[1] * .8))
        self.bind("<Prior>", lambda _: self.scroll(-self.area[1] * .8))

    def layout(self, image, x, y, w, h):
        self.place(x=x, y=y, width=w, height=h)
        self.back = ImageTk.PhotoImage(image.crop((x, y, x+w, y+h)))
        self.delete("background")
        self.create_image(0, 0, image=self.back, anchor="nw", tags="background")
        self.tag_lower("background")
        if self.area != (w, h):
            self.area = w, h
            self.render()

    def show(self, value):
        if self.value != value:
            self.value = value
            self.render()

    def lines(self):
        if self.dialogue:
            for stamp, role, message in self.value or []:
                manager = role == "manager"
                parts = message.split("\n")
                sender = {"manager": "Main->Player：", "reply": "Player->Main："}.get(role, "Player：")
                yield (stamp + "  ", sender,
                       PLUM if manager else TEAL, self.bold, parts[0])
                for part in parts[1:]:
                    yield "", "", None, self.normal, part
        else:
            for line in (self.value or "").splitlines():
                match = re.match(r"^\d{2}:\d{2}:\d{2}  ", line)
                end = match.end() if match else 0
                yield line[:end], "", None, self.normal, line[end:]

    def render(self):
        self.delete("content")
        w, h = self.area
        if w < 20:
            return
        # Canvas wraps each complete paragraph. The colored prefix overlays reserved space.
        y = 2
        for stamp, prefix, color, font, body in self.lines():
            x = 4
            if stamp:
                self.create_text(x, y, text=stamp, font=self.normal, fill=OCHRE, anchor="nw", tags="content")
                x += self.normal.measure(stamp)
            if prefix:
                self.create_text(x, y, text=prefix, font=font, fill=color,
                                 anchor="nw", tags="content")
            x += font.measure(prefix) if prefix else 0
            first_line_drawn = bool((stamp or prefix) and body)
            if first_line_drawn:
                lo, hi = 0, len(body)
                while lo < hi:
                    mid = (lo+hi+1)//2
                    if self.normal.measure(body[:mid]) <= w-x-6:
                        lo = mid
                    else:
                        hi = mid-1
                self.create_text(x, y, text=body[:lo], font=self.normal, fill="black",
                                 anchor="nw", tags="content")
                body = body[lo:]
                y += self.normal.metrics("linespace")
            if body:
                item = self.create_text(4, y, text=body, font=self.normal, fill="black",
                                        anchor="nw", width=w-10, tags="content")
                y = self.bbox(item)[3]
            elif not first_line_drawn:
                y += self.normal.metrics("linespace")
            y += 3
        self.total = y
        self.offset = max(0, min(self.total-h, self.offset))
        self.move("content", 0, -self.offset)

    def scroll(self, delta):
        offset = max(0, min(self.total-self.area[1], self.offset+delta))
        self.move("content", 0, self.offset-offset)
        self.offset = offset


class HUD:
    def __init__(self,root,port,chat_log=None):
        self.root=root
        assets=Path(__file__).resolve().parent / "local" / "assets"
        self.font_path=assets/"Lolita.ttf"
        self.font_loaded = self.font_path.is_file() and ctypes.windll.gdi32.AddFontResourceExW(str(self.font_path),16,None)
        self.family = "Lolita" if self.font_loaded else "Microsoft YaHei UI"
        root.title(window_title(port))
        root.minsize(700,470)
        position(root)
        background = assets / "arcaea3.png"
        self.art = Image.open(background).convert("RGB") if background.is_file() else Image.new("RGB",(16,9),"#b8cbe1")
        self.map_renderer=PreviewMap(assets/"map")
        self.canvas=tk.Canvas(root,bg="#dce8f4",highlightthickness=0)
        self.canvas.pack(fill="both",expand=True)
        self.surface=tk.Label(self.canvas,bg="#172033",fg="#e6ebff",font=(self.family,16))
        self.preview=GamePreview(root,self.surface)
        self.timers=LevelTimers(Path(__file__).with_name("runs") / f"level-times-{port}.json")
        self.feeds=[Feed(self.canvas,self.family,dialogue=True), Feed(self.canvas,self.family), Feed(self.canvas,self.family)]
        self.pin=False
        self.last_board=None
        self.is_world=False
        self.meta=("等待游戏连接","玩家未连接","")
        self.photos=[]
        self.map_photo=None
        self.map_box=None
        self.pending=None
        self.canvas.bind("<Configure>",self.resized)
        self.canvas.tag_bind("pin","<Button-1>",self.toggle)
        self.q=SimpleQueue()
        self.paint_ack = freeze_folder(port) / "hud-painted.txt"
        self.last_ack = None
        self.stop=threading.Event()
        threading.Thread(target=worker,args=(port,self.q,self.stop,chat_log),daemon=True).start()
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.after(100,self.refresh)

    def resized(self,event):
        if self.pending:self.root.after_cancel(self.pending)
        self.pending=self.root.after(45,self.layout)

    def toggle(self,_):
        self.pin=not self.pin
        self.root.attributes("-topmost",self.pin)
        self.canvas.itemconfigure("pin",text="取消置顶" if self.pin else "置顶")

    def text(self,x,y,s,size,tag=None,width=None,color=INK):
        options=dict(anchor="nw",text=s,font=(self.family,size),fill=color)
        if tag:options["tags"]=tag
        if width:options["width"]=width
        return self.canvas.create_text(x,y,**options)

    def layout(self):
        self.pending=None
        c=self.canvas
        w,h=c.winfo_width(),c.winfo_height()
        if min(w,h)<100:return
        split,top,mid=int(w*.695),int(h*.67),int(w*.46)
        base=ImageOps.fit(self.art,(w,h),method=Image.Resampling.LANCZOS)
        # One continuous illustration, with a translucent wash for text contrast.
        base=Image.blend(base,Image.new("RGB",(w,h),"#eef3ff"),.57)
        c.delete("all")
        for a,b,x,y in [(split,0,split,h),(0,top,w,top),(mid,top,mid,h)]:
            c.create_line(a,b,x,y,fill="#8392ad")
        self.surface.place(x=0,y=0,width=split,height=top)
        pad=12
        right=split+pad
        title_size=23
        title_font=tkfont.Font(root=self.root,family=self.family,size=title_size)
        while title_size>8 and title_font.measure(HUD_TITLE)>w-split-2*pad:
            title_size-=1
            title_font.configure(size=title_size)
        gap=max(6,round(self.root.winfo_fpixels("4p")))
        title=self.text(right,pad,HUD_TITLE,title_size,"title",color=INDIGO)
        status_y=c.bbox(title)[3]+gap
        pin_font=tkfont.Font(root=self.root,family=self.family,size=10)
        pin_x=w-pad-pin_font.measure("取消置顶")-2
        pin=self.text(pin_x,status_y,"取消置顶" if self.pin else "置顶",10,"pin",color=SLATE)
        status=self.text(right,status_y,self.meta[0],13,"status",max(1,pin_x-right-gap),color="black")
        player_y=max(c.bbox(pin)[3],c.bbox(status)[3])+gap
        clock=self.text(right,player_y,self.meta[2],11,"clock",w-right-pad,color=OCHRE)
        player_y=c.bbox(clock)[3]+gap
        player=self.text(right,player_y,self.meta[1],10,"player",w-right-pad,color=SLATE)
        caption=self.text(right,c.bbox(player)[3]+2*gap,"玩家与管理对话",14,"caption_title",color=INDIGO)
        caption_body=c.bbox(caption)[3]+gap

        headers=[self.text(x,top+gap,title,14,color=INDIGO) for x,title in
                 ((pad,"你的指令"),(mid+pad,"操作与结果"),(right,"地图"))]
        bottom_body=max(c.bbox(header)[3] for header in headers)+gap
        map_rect=(right,bottom_body,w-pad,max(bottom_body+1,h-gap))
        well=base.crop(map_rect)
        base.paste(Image.blend(well,Image.new("RGB",well.size,"#263552"),.69),map_rect[:2])
        self.back=ImageTk.PhotoImage(base)
        background=c.create_image(0,0,anchor="nw",image=self.back)
        c.tag_lower(background)

        for feed,(x,y,fw,fh) in zip(self.feeds,[(right,caption_body,w-right-pad,top-caption_body-gap),
                    (pad,bottom_body,mid-2*pad,h-bottom_body-gap),
                    (mid+pad,bottom_body,split-mid-2*pad,h-bottom_body-gap)]):
            feed.layout(base,x,y,max(1,fw),max(1,fh))
        self.map_box=(right,bottom_body,map_rect[2]-right,map_rect[3]-bottom_body)
        self.draw()

    def draw(self):
        if not self.map_box:return
        self.canvas.delete("board")
        x,y,w,h=self.map_box
        if not self.last_board:
            self.canvas.create_text(x+8,y+5,anchor="nw",text="等待地图观测",font=(self.family,10),fill="#e9efff",tags="board")
            return
        image=self.map_renderer.render(self.last_board,w,h,self.is_world)
        self.map_photo=ImageTk.PhotoImage(image)
        self.canvas.create_image(x,y,anchor="nw",image=self.map_photo,tags="board")

    def refresh(self):
        try:
            packet = self.q.get_nowait()
            while not self.q.empty():
                packet = self.q.get_nowait()
            state,actions,captions,player,commands,barrier = packet
        except Empty:
            self.root.after(16,self.refresh)
            return
        obs=(state or {}).get("observation") or {}
        t=next((t for t in obs.get("timelines",[]) if t["id"]==obs.get("current_timeline_id")),None)
        world = bool(obs.get("is_world"))
        if t != self.last_board or world != self.is_world:
            self.last_board, self.is_world = t, world
            self.draw()
        label="  ".join(str(v) for v in (obs.get("level_id"),obs.get("level_name")) if v)
        clock = f"回合 {t['local_time']}" if t else ""
        puzzle = obs.get("level_id") if obs.get("is_world") is False and not (state or {}).get("stale") else None
        frozen = bool((state or {}).get("thinking_frozen"))
        if frozen:
            label += " · 思考冻结"
        seconds = self.timers.observe(None if frozen else puzzle)
        if frozen and puzzle:
            seconds = int(self.timers.seconds.get(puzzle, 0))
        if puzzle:
            clock += f" · 计时 {seconds//3600:02d}:{seconds//60%60:02d}:{seconds%60:02d}"
        self.meta=(label or ("等待进入存档" if state else "等待游戏连接"),
                   f"模型  {player[0]}   ·   推理  {player[1]}" if player[0]!="—" else "玩家未连接",clock)
        old_bounds=[self.canvas.bbox(tag) for tag in ("status","clock","player")]
        self.canvas.itemconfigure("clock",text=clock)
        self.canvas.itemconfigure("status",text=self.meta[0])
        self.canvas.itemconfigure("player",text=self.meta[1])
        if old_bounds and any(before and after and before[3]!=after[3] for before,after in
                              zip(old_bounds,(self.canvas.bbox("status"),self.canvas.bbox("player")))):
            self.resized(None)
        self.feeds[1].show(commands)
        if state:
            self.feeds[0].show(captions)
            self.feeds[2].show(feed_text(actions) or "等待操作回执")
            if barrier and barrier != self.last_ack:
                if self.pending:
                    self.root.after_cancel(self.pending)
                    self.layout()
                self.root.update_idletasks()
                ctypes.windll.dwmapi.DwmFlush()
                ctypes.windll.dwmapi.DwmFlush()
                temp = self.paint_ack.with_suffix(".tmp")
                temp.write_text(barrier, encoding="ascii")
                temp.replace(self.paint_ack)
                self.last_ack = barrier
        self.root.after(16,self.refresh)

    def close(self):
        self.timers.observe(None)
        self.preview.close()
        self.stop.set()
        self.root.destroy()
        if self.font_loaded:
            ctypes.windll.gdi32.RemoveFontResourceExW(str(self.font_path),16,None)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--chat-log", type=Path, help="绑定一个 Codex 会话的本机 JSONL 日志")
    args = p.parse_args()
    binding = Path(__file__).with_name("runs") / f"hud-chat-{args.port}.json"
    chat_log = None
    if args.chat_log:
        chat_log = args.chat_log.resolve(strict=True)
        binding.parent.mkdir(parents=True, exist_ok=True)
        binding.write_text(json.dumps(str(chat_log)), encoding="utf-8")
    elif binding.is_file():
        chat_log = json.loads(binding.read_text(encoding="utf-8"))
    USER.SetProcessDPIAware()
    title = window_title(args.port)
    import hashlib
    window_key = "ThetaHUD-" + hashlib.sha256(str(Path(__file__).resolve()).encode()).hexdigest()[:12] + f"-{args.port}"
    existing = 0
    def find(hwnd, unused):
        nonlocal existing
        if USER.GetPropW(hwnd, window_key):
            existing = hwnd
            return False
        return True
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)(find)
    USER.EnumWindows(callback,0)
    if existing:
        USER.ShowWindow(existing, 9)
        return
    root = tk.Tk()
    HUD(root, args.port, chat_log)
    root.update_idletasks()
    USER.SetPropW(USER.GetAncestor(root.winfo_id(),2),window_key,1)
    root.mainloop()


if __name__ == "__main__":
    main()
