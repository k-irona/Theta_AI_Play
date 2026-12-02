"""Dedicated local OBS profile for recording the HUD during freeze-mode batches."""
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import time
import winreg

import obsws_python as ws


ROOT = Path(__file__).resolve().parent
HOME = Path(os.environ["LOCALAPPDATA"]) / "ThetaHUDRecorder"
CONFIG = HOME / "config" / "obs-studio"
OUTPUT = ROOT / "local" / "recordings"
HUD = "茜塔与世界线悖论:TkTopLevel:pythonw.exe"


def prepare():
    """Keep OBS user settings and personal sources out of the recording profile."""
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\OBS Studio") as key:
        installed = Path(winreg.QueryValue(key, None))
    for area in ("bin", "data", "obs-plugins"):
        for path in (installed / area).rglob("*"):
            if not path.is_file():
                continue
            target = HOME / path.relative_to(installed)
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.link(path, target)
                except OSError:
                    shutil.copy2(path, target)
    config = CONFIG / "plugin_config/obs-websocket/config.json"
    if not config.exists():
        config.parent.mkdir(parents=True, exist_ok=True)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        config.write_text(json.dumps(dict(server_enabled=True, server_port=port,
            auth_required=True, server_password=secrets.token_urlsafe(32), first_load=False)), encoding="utf8")
    output = OUTPUT.as_posix()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    profile = CONFIG / "basic/profiles/ThetaHUD/basic.ini"
    profile.parent.mkdir(parents=True, exist_ok=True)
    profile.write_text(f"""[General]
Name=ThetaHUD
[Output]
Mode=Simple
FilenameFormatting=ThetaHUD-%CCYY-%MM-%DD_%hh-%mm-%ss
[SimpleOutput]
FilePath={output}
RecQuality=Small
RecFormat2=mkv
RecEncoder=nvenc
[Video]
BaseCX=1920
BaseCY=1080
OutputCX=1920
OutputCY=1080
FPSCommon=60
FPSType=0
""",encoding="utf8")
    (CONFIG / "user.ini").write_text("[General]\nFirstRun=true\n[Basic]\nProfile=ThetaHUD\nProfileDir=ThetaHUD\nConfigOnNewProfile=false\n[BasicWindow]\nPreviewEnabled=false\n",encoding="utf8")
    (CONFIG / "global.ini").write_text("[General]\nEnableAutoUpdates=false\n",encoding="utf8")


def connect():
    settings = json.loads((CONFIG / "plugin_config/obs-websocket/config.json").read_text(encoding="utf8"))
    return ws.ReqClient(host="127.0.0.1", port=settings["server_port"],
                        password=settings["server_password"], timeout=5)


class Recorder:
    def __init__(self, port):
        self.client = connect()
        self.started = False
        scene = self.client.get_scene_list().current_program_scene_name
        name = "Theta HUD"
        window = HUD if port == 8765 else HUD.replace(":TkTopLevel", f" ({port}):TkTopLevel")
        settings = {"window":window,"method":2,"priority":0,"client_area":True,"cursor":False}
        inputs = self.client.get_input_list().inputs
        if not any(i["inputName"] == name for i in inputs):
            self.client.create_input(scene,name,"window_capture",settings,True)
        else:
            self.client.set_input_settings(name,settings,True)
        # Limit audio to the game window in this dedicated scene.
        for item in self.client.get_input_list().inputs:
            if item["inputKind"] in ("wasapi_input_capture","wasapi_output_capture"):
                self.client.set_input_mute(item["inputName"],True)
        if not any(i["inputName"] == "Theta Game Audio" for i in inputs):
            self.client.create_input(scene,"Theta Game Audio","wasapi_process_output_capture",
                {"window":"Theta and Paralldox on Worldlines:UnityWndClass:Theta and Paralldox on Worldlines.exe","priority":0},True)
        if self.client.get_record_status().output_active:
            raise RuntimeError("The dedicated OBS recorder already has an active recording.")

    def resume(self):
        if self.started:
            self.client.resume_record()
        else:
            self.client.start_record()
            self.started = True
        self.verify(False)

    def verify(self, paused):
        for _ in range(40):
            status = self.client.get_record_status()
            if status.output_active and status.output_paused == paused:
                return
            time.sleep(.05)
        raise RuntimeError("OBS did not confirm the requested recording state.")

    def pause(self):
        if self.started:
            self.client.pause_record()
            self.verify(True)

    def finish(self):
        if self.started:
            path = self.client.stop_record().output_path
            self.started = False
            return path


if __name__ == "__main__":
    # Reuse the dedicated server on repeat launches; never start a competing encoder.
    cfg = CONFIG / "plugin_config/obs-websocket/config.json"
    if cfg.exists():
        try:
            existing = connect()
        except (OSError, ConnectionError):
            pass
        else:
            existing.disconnect()
            print("Dedicated OBS recorder is already available.")
            raise SystemExit(0)
    prepare()
    exe = HOME / "bin/64bit/obs64.exe"
    subprocess.Popen([str(exe),"--portable","--multi","--minimize-to-tray","--disable-shutdown-check",
                      "--disable-missing-files-check","--profile","ThetaHUD"],cwd=exe.parent)
