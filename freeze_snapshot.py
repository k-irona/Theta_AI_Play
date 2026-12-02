"""Read the last settled observation only while its freeze owner is alive and holding."""
import json
from pathlib import Path


def folder(port):
    return Path(__file__).resolve().parent / "runs" / f"freeze-{int(port)}"


def frozen_record(port, path):
    root = folder(port)
    try:
        info = json.loads((root / "controller.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    import pywintypes
    import win32event
    try:
        handle = win32event.OpenEvent(0x100000, False, info["event"])
    except pywintypes.error as error:
        if error.winerror == 2:
            return None
        raise
    try:
        if win32event.WaitForSingleObject(handle, 0) != 0:
            return None
        endpoint = path.partition("?")[0]
        if endpoint not in ("state", "health", "describe"):
            raise ValueError("Game is frozen. Submit a planned freeze batch or turn freeze mode off.")
        record = json.loads((root / (endpoint + ".json")).read_text(encoding="utf-8"))
        if endpoint == "state":
            record["thinking_frozen"] = True
        return record
    finally:
        handle.Close()
