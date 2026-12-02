"""Hold a settled Theta process while planning, then play a checked batch over the game API."""
import argparse
from contextlib import ExitStack
import ctypes as ct
from ctypes import wintypes as wt
import json
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time

import win32api
import win32event
import win32gui
import win32process

from freeze_snapshot import folder
from theta import Client, GameError, fingerprint, input_lock


TITLE = "Theta and Paralldox on Worldlines"
GAME_EXE = TITLE + ".exe"


def publish(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


class GameHold:
    def __init__(self, port, cleanup):
        hwnd = win32gui.FindWindow(None, TITLE)
        if not hwnd:
            raise GameError("Theta game window not found.")
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        # Confirm that this exact game process owns the local API being played.
        cmd = f"(Get-NetTCPConnection -State Listen -LocalPort {int(port)} -LocalAddress 127.0.0.1).OwningProcess"
        owner = subprocess.check_output(["powershell", "-NoProfile", "-Command", cmd],
                                        text=True, creationflags=subprocess.CREATE_NO_WINDOW).strip()
        if owner != str(pid):
            raise GameError("Game window and loopback API have different owners.")
        self.process = win32api.OpenProcess(0x100000 | 0x1000 | 0x200 | 0x800, False, pid)
        cleanup.callback(self.process.Close)
        image = ct.create_unicode_buffer(32768)
        length = wt.DWORD(len(image))
        if not ct.windll.kernel32.QueryFullProcessImageNameW(wt.HANDLE(int(self.process)), 0,
                                                             image, ct.byref(length)):
            raise ct.WinError()
        if Path(image.value).name.casefold() != GAME_EXE.casefold():
            raise GameError("Unexpected game executable.")
        nt = ct.windll.ntdll
        self.handle = wt.HANDLE()
        create = nt.NtCreateProcessStateChange
        create.argtypes = [ct.POINTER(wt.HANDLE), wt.DWORD, ct.c_void_p, wt.HANDLE, wt.DWORD]
        self.change = nt.NtChangeProcessState
        self.change.argtypes = [wt.HANDLE, wt.HANDLE, ct.c_int, ct.c_void_p, ct.c_size_t, wt.DWORD]
        self.check(create(ct.byref(self.handle), 1, None, int(self.process), 0))
        # Windows releases this object's outstanding freeze even on controller termination.
        cleanup.callback(ct.windll.kernel32.CloseHandle, self.handle)
        self.held = False

    @staticmethod
    def check(status):
        if status < 0:
            raise GameError(f"Windows state change failed: 0x{status & 0xffffffff:08x}")

    def hold(self, wanted):
        if wanted != self.held:
            self.check(self.change(self.handle, int(self.process), 0 if wanted else 1, None, 0, 0))
            self.held = wanted


def stable(client, session):
    deadline = time.monotonic() + 12
    previous = None
    while time.monotonic() < deadline:
        state = client.state()
        if state["session_id"] != session:
            raise GameError("Game session changed.")
        modal = state["ui"].get("modal") or {}
        if (state["level_instance_id"] and not state["busy"] and not state["stale"]
                and not state["active_request_id"] and state["mode"] != "transition"
                and not state.get("observation_error") and not modal.get("typing")):
            key = (state["level_instance_id"], state["context_id"], fingerprint(state))
            if key == previous:
                return state
            previous = key
        else:
            previous = None
        time.sleep(.1)
    raise GameError("No stable board available. Game left running.")


def serve(port, record_hud=False, standby=False):
    root = folder(port)
    root.mkdir(parents=True, exist_ok=True)
    client = Client(port, board_only=True)
    with input_lock(port), ExitStack() as cleanup:
        target = GameHold(port, cleanup)
        health = client.api("health")
        session = health["session_id"]
        actions = client.api("describe")
        publish(root / "describe.json", actions)
        token = secrets.token_hex(32)
        name = "Local\\ThetaThinking-" + secrets.token_hex(16)
        held_event = win32event.CreateEvent(None, True, False, name)
        cleanup.callback(held_event.Close)
        server = cleanup.enter_context(socket.socket())
        server.bind(("127.0.0.1", 0))
        server.listen(4)
        server.settimeout(.5)
        info = root / "controller.json"
        cleanup.callback(info.unlink, missing_ok=True)
        publish(info, dict(port=server.getsockname()[1], token=token, event=name))

        recorder = None
        if record_hud:
            from obs_recorder import Recorder
            recorder = Recorder(port)
            cleanup.callback(recorder.client.disconnect)
            cleanup.callback(recorder.finish)
        recording_enabled = bool(recorder) and not standby
        last_output = None
        frozen_since = 0

        def announce(msg, steps):
            from host import publish as narrate
            note = msg.get("note")
            if note:
                narrate(client, "player", note)
                return
            captions = client.log_dir / session / "captions"
            for path in sorted(captions.glob("*.json"), reverse=True):
                if int(path.name.partition("-")[0]) < frozen_since:
                    break
                if json.loads(path.read_text(encoding="utf8")).get("role") in ("reply", "player"):
                    return
            from hud import ACTIONS
            route = "、".join(ACTIONS.get(action, action) for action in steps[:8])
            if len(steps) > 8:
                route += "等"
            text = f"执行已规划的 {len(steps)} 步：{route}。" if steps else "等待游戏自动切场，观察下一处稳定棋盘。"
            narrate(client, "player", text)

        live_path = root / "hud-live.json"
        ack_path = root / "hud-painted.txt"
        cleanup.callback(live_path.unlink, missing_ok=True)
        cleanup.callback(ack_path.unlink, missing_ok=True)

        def show_state(state, frozen, wait_for_paint=False):
            ticket = secrets.token_hex(12)
            publish(live_path, dict(ticket=ticket, barrier=wait_for_paint, state=state,
                                    event=name, frozen=frozen))
            if wait_for_paint:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    try:
                        if ack_path.read_text(encoding="ascii") == ticket:
                            return
                    except FileNotFoundError:
                        pass
                    time.sleep(.01)
                raise GameError("HUD did not confirm painting the recording boundary.")

        def start_segment():
            if recording_enabled:
                show_state(state, False, wait_for_paint=True)
            thaw()
            if recording_enabled:
                recorder.resume()

        def freeze():
            nonlocal frozen_since
            state = stable(client, session)
            health["level_instance_id"] = state["level_instance_id"]
            health["level_ready"] = True
            publish(root / "health.json", health)
            publish(root / "state.json", state)
            if recorder and recorder.started:
                try:
                    show_state(state, False, wait_for_paint=True)
                finally:
                    recorder.pause()
            target.hold(True)
            frozen_since = time.time_ns()
            win32event.SetEvent(held_event)
            show_state(state, True)
            return state

        def thaw():
            target.hold(False)
            win32event.ResetEvent(held_event)

        state = freeze()
        while win32event.WaitForSingleObject(target.process, 0) != 0:
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            with conn:
                conn.settimeout(5)
                records = []
                quitting = False
                output = None
                try:
                    with conn.makefile("rb") as stream:
                        msg = json.loads(stream.readline(32768))
                    if not secrets.compare_digest(msg.get("token", ""), token):
                        raise GameError("Unknown controller token.")
                    op = msg["op"]
                    if op == "off":
                        thaw()
                        quitting = True
                    elif op == "record":
                        if not recorder:
                            raise GameError("Controller has no OBS recorder.")
                        if msg.get("expected_hash") != fingerprint(state):
                            raise GameError("Recording start differs from the frozen board.")
                        if not recording_enabled:
                            last_output = None
                        recording_enabled = True
                    elif op == "finish":
                        if recorder and recorder.started:
                            last_output = recorder.finish()
                        output = last_output
                        recording_enabled = False
                    elif op == "batch":
                        steps = msg["actions"]
                        if not isinstance(steps, list) or not 1 <= len(steps) <= 128 or any(
                                a not in actions["actions"] for a in steps):
                            raise GameError("Expected 1–128 supported game actions.")
                        if msg["expected_hash"] != fingerprint(state):
                            raise GameError("Frozen starting board changed.")
                        announce(msg, steps)
                        instance = state["level_instance_id"]
                        try:
                            start_segment()
                            for action in steps:
                                rec, after = client._step(action, fingerprint(state), 40, None)
                                records.append(rec)
                                changed = after["mode"] != state["mode"] or after["level_instance_id"] != instance
                                state = after
                                show_state(state, False)
                                if changed or rec["outcome"] != "applied":
                                    break
                        finally:
                            if target.held:
                                show_state(state, True)
                            else:
                                state = freeze()
                    elif op == "wait":
                        if msg["expected_hash"] != fingerprint(state):
                            raise GameError("Frozen starting board changed.")
                        announce(msg, [])
                        origin = (state["level_instance_id"], state["context_id"], state["mode"])
                        deadline = time.monotonic() + 8
                        try:
                            start_segment()
                            while time.monotonic() < deadline:
                                time.sleep(.12)
                                sample = client.state()
                                if sample["session_id"] != session:
                                    raise GameError("Game session changed.")
                                if (sample["level_instance_id"], sample["context_id"], sample["mode"]) != origin:
                                    break
                        finally:
                            if target.held:
                                show_state(state, True)
                            else:
                                state = freeze()
                    elif op != "status":
                        raise GameError("Unknown freeze command.")
                    reply = dict(ok=True, frozen=target.held, records=records, output=output,
                                 recording_available=bool(recorder), recording_enabled=recording_enabled,
                                 recording_started=bool(recorder and recorder.started),
                                 level=(state["observation"] or {}).get("level_id"),
                                 board_hash=fingerprint(state))
                except Exception as error:
                    reply = dict(ok=False, error=str(error), frozen=target.held, records=records)
                    if not target.held:
                        quitting = True
                try:
                    conn.sendall(json.dumps(reply).encode() + b"\n")
                except OSError:
                    pass
                if quitting:
                    break


def request(port, op, actions=None, expected_hash=None, note=None):
    info = json.loads((folder(port) / "controller.json").read_text(encoding="utf-8"))
    with socket.create_connection(("127.0.0.1", info["port"]), timeout=3) as conn:
        conn.settimeout(60 + 45 * len(actions or []))
        msg = dict(token=info["token"], op=op, actions=actions, expected_hash=expected_hash, note=note)
        conn.sendall(json.dumps(msg).encode() + b"\n")
        with conn.makefile("rb") as stream:
            return json.loads(stream.readline())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    sub = parser.add_subparsers(dest="op", required=True)
    server = sub.add_parser("serve")
    server.add_argument("--record-hud", action="store_true")
    server.add_argument("--standby", action="store_true", help="Wait for record before capturing batches")
    sub.add_parser("record").add_argument("--expected-hash", required=True)
    for op in ("off", "status", "finish"):
        sub.add_parser(op)
    wait = sub.add_parser("wait", help="Allow an automatic transition without sending input")
    wait.add_argument("--expected-hash", required=True)
    batch = sub.add_parser("batch")
    batch.add_argument("--expected-hash", required=True)
    batch.add_argument("actions", nargs="+")
    batch.add_argument("--note")
    wait.add_argument("--note")
    args = parser.parse_args()
    try:
        if args.op == "serve":
            if args.standby and not args.record_hud:
                parser.error("--standby requires --record-hud")
            serve(args.port, args.record_hud, args.standby)
        else:
            result = request(args.port, args.op, getattr(args, "actions", None), getattr(args, "expected_hash", None), getattr(args, "note", None))
            print(json.dumps(result, ensure_ascii=False))
            sys.exit(0 if result["ok"] else 1)
    except (OSError, ValueError, GameError) as error:
        sys.exit(str(error))
