"""Local spectator window for Theta TAS. The HUD only reads game state and journals."""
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

from pathlib import Path
from command_feed import CommandFeed
from game_preview import GamePreview
from player_info import PlayerInfo
from theta import Client, GameError

BG = "#f5f0e8"
PANEL = "#f5f0e8"
INK = "#302c34"
MUTED = "#736c70"
RULE = "#c8c0b9"
ACCENT = "#955467"
MINT = "#64beae"
GOLD = "#dfb570"
LILAC = "#a593c5"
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
    width = min(1360, area.right - area.left - 28)
    height = min(890, area.bottom - area.top - 58)
    x = area.left + (area.right-area.left-width)//2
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
            captions.append((path.name, json.loads(path.read_text(encoding="utf-8"))["text"]))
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
    cursor = 0
    while not stop.is_set():
        binding = Path(__file__).with_name("runs") / f"hud-chat-{port}.json"
        try:
            current = Path(json.loads(binding.read_text(encoding="utf-8"))) if binding.exists() else None
            if current and current != commands.path:
                commands = CommandFeed(current)
        except (OSError, ValueError):
            pass
        try:
            state = client.api(f"state?after_event_id={cursor}")
            actions, captions = read_feed(client.log_dir / state["session_id"])
            cursor = state["event_cursor"]
            output.put((state, actions, captions, player.read(client.log_dir / state["session_id"]), commands.read()))
        except (GameError, OSError, KeyError):
            cursor = 0
            output.put((None, [], [], ("—", "—"), commands.read()))
        stop.wait(1)


class Feed(tk.Canvas):
    def __init__(self,parent,family):
        super().__init__(parent,highlightthickness=0,borderwidth=0)
        self.picture=None
        self.wall=self.create_image(0,0,anchor="nw")
        self.line=self.create_text(0,0,anchor="nw",font=(family,11),fill="#172745")
        self.offset=0
        self.value=None
        self.bind("<MouseWheel>",self.wheel)
        self.bind("<Button-1>",lambda _:self.focus_set())
        self.bind("<Next>",lambda _:self.scroll(self.winfo_height()*.8))
        self.bind("<Prior>",lambda _:self.scroll(-self.winfo_height()*.8))

    def layout(self,image,x,y,w,h):
        self.place(x=x,y=y,width=w,height=h)
        self.picture=ImageTk.PhotoImage(image.crop((x,y,x+w,y+h)))
        self.itemconfigure(self.wall,image=self.picture)
        self.itemconfigure(self.line,width=max(20,w-14))
        self.scroll(0)

    def show(self,text):
        if self.value!=text:
            self.value=text
            self.itemconfigure(self.line,text=text)
            self.scroll(0)

    def wheel(self,event):
        self.scroll(-event.delta/120*45)

    def scroll(self,delta):
        box=self.bbox(self.line)
        total=box[3]-box[1] if box else 0
        self.offset=max(0,min(self.offset+delta,total-self.winfo_height()+6))
        self.coords(self.line,2,2-self.offset)
        self.delete("thumb")
        h=self.winfo_height()
        if total>h and h>1:
            y=h*self.offset/total
            self.create_line(self.winfo_width()-3,y,self.winfo_width()-3,min(h,y+h*h/total),
                             width=2,fill="#818fb0",tags="thumb")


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
        self.feeds=[Feed(self.canvas,self.family) for _ in range(3)]
        self.pin=False
        self.last_board=None
        self.meta=("等待游戏连接","玩家未连接","")
        self.photos=[]
        self.map_photo=None
        self.map_box=None
        self.pending=None
        self.canvas.bind("<Configure>",self.resized)
        self.canvas.tag_bind("pin","<Button-1>",self.toggle)
        self.q=SimpleQueue()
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

    def text(self,x,y,s,size,tag=None,width=None):
        options=dict(anchor="nw",text=s,font=(self.family,size),fill="#14254a")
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
        self.root.after_idle(self.update_preview)
        pad=12
        right=split+pad
        title_size=23
        title_font=tkfont.Font(root=self.root,family=self.family,size=title_size)
        while title_size>8 and title_font.measure(HUD_TITLE)>w-split-2*pad:
            title_size-=1
            title_font.configure(size=title_size)
        gap=max(6,round(self.root.winfo_fpixels("4p")))
        title=self.text(right,pad,HUD_TITLE,title_size,"title")
        status_y=c.bbox(title)[3]+gap
        pin_font=tkfont.Font(root=self.root,family=self.family,size=10)
        pin_x=w-pad-pin_font.measure("取消置顶")-2
        pin=self.text(pin_x,status_y,"取消置顶" if self.pin else "置顶",10,"pin")
        status=self.text(right,status_y,self.meta[0],13,"status",max(1,pin_x-right-gap))
        player_y=max(c.bbox(pin)[3],c.bbox(status)[3])+gap
        player=self.text(right,player_y,self.meta[1],10,"player",w-right-pad)
        caption=self.text(right,c.bbox(player)[3]+2*gap,"公开解说",14,"caption_title")
        caption_body=c.bbox(caption)[3]+gap

        headers=[self.text(x,top+gap,title,14) for x,title in
                 ((pad,"你的指令"),(mid+pad,"游戏回执"),(right,"地图"))]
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

    def update_preview(self):
        if self.root.winfo_ismapped():
            self.surface.configure(text="" if self.preview.update() else "等待游戏窗口")

    def draw(self):
        if not self.map_box:return
        self.canvas.delete("board")
        x,y,w,h=self.map_box
        if not self.last_board:
            self.canvas.create_text(x+8,y+5,anchor="nw",text="等待地图观测",font=(self.family,10),fill="#e9efff",tags="board")
            return
        image=self.map_renderer.render(self.last_board,w,h)
        self.map_photo=ImageTk.PhotoImage(image)
        self.canvas.create_image(x,y,anchor="nw",image=self.map_photo,tags="board")

    def refresh(self):
        try:
            state,actions,captions,player,commands=self.q.get_nowait()
        except Empty:
            self.root.after(180,self.refresh)
            return
        self.update_preview()
        obs=(state or {}).get("observation") or {}
        t=next((t for t in obs.get("timelines",[]) if t["id"]==obs.get("current_timeline_id")),None)
        label="  ".join(str(v) for v in (obs.get("level_id"),obs.get("level_name")) if v)
        if t: label+=f" · 回合 {t['local_time']}"
        self.meta=(label or ("等待进入存档" if state else "等待游戏连接"),
                   f"模型  {player[0]}   ·   推理  {player[1]}" if player[0]!="—" else "玩家未连接","")
        old_bounds=[self.canvas.bbox(tag) for tag in ("status","player")]
        self.canvas.itemconfigure("status",text=self.meta[0])
        self.canvas.itemconfigure("player",text=self.meta[1])
        if old_bounds and any(before and after and before[3]!=after[3] for before,after in
                              zip(old_bounds,(self.canvas.bbox("status"),self.canvas.bbox("player")))):
            self.resized(None)
        if t!=self.last_board:self.last_board=t;self.draw()
        self.feeds[1].show(commands)
        if state:
            self.feeds[0].show(feed_text(captions) or "等待玩家解说")
            self.feeds[2].show(feed_text(actions) or "等待操作回执")
        self.root.after(180,self.refresh)

    def close(self):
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
