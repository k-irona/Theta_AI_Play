"""Theta turn-based TAS client. Python 3.10+, standard library only."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parent
VERSION = "theta-tas/1"


class GameError(RuntimeError):
    pass


@contextmanager
def input_lock(port):
    """Single writer per Windows user and game port, released if the client exits."""
    import msvcrt
    path = Path(tempfile.gettempdir()) / f"theta-tas-{port}.lock"
    with path.open("a+b") as lock:
        if path.stat().st_size == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise GameError("Another TAS client is submitting an action.") from exc
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fingerprint(state):
    """Compare logical boards, not wall time, renderer or the undo/redo stacks."""
    obs = state.get("observation") or {}
    timelines = []
    for item in obs.get("timelines", []):
        timelines.append({k: v for k, v in item.items() if k != "history"})
    modal = dict(state.get("ui", {}).get("modal") or {})
    for transient in ("instance_id", "displayed_text", "typing", "confirm_effect", "ready_to_confirm"):
        modal.pop(transient, None)
    board = {k: obs.get(k) for k in ("scene", "level_id", "current_timeline_id",
             "completed", "goal_points", "cages", "light_cone", "world")}
    if not obs.get("is_world"):
        board.pop("world")
    board["cages"] = sorted(({k: v for k, v in cage.items() if k != "id"}
                             for cage in obs.get("cages", [])), key=encode)
    board.update(timelines=timelines, mode=state.get("mode"), modal=modal,
                 menu=state.get("ui", {}).get("menu"))
    return hashlib.sha256(encode(board).encode()).hexdigest()


def compact(state):
    obs = state.get("observation") or {}
    result = {k: state.get(k) for k in ("level_instance_id", "context_id", "mode", "busy", "stale",
                                        "active_request_id", "recovery_request_id", "observation_error")}
    result.update(level=obs.get("level_id"), name=obs.get("level_name"),
                  completed=obs.get("completed"), current=obs.get("current_timeline_id"),
                  ui=state.get("ui"), board_hash=fingerprint(state), timelines=[])
    for timeline in obs.get("timelines", []):
        entities = [dict(type=e["type"], id=e["id"], at=e["position"], face=e.get("face"),
                         **({"player": e["player"]} if "player" in e else {}))
                    for e in timeline["entities"] if e["active"] and not e["destroyed"]]
        result["timelines"].append(dict(id=timeline["id"], time=timeline["local_time"],
                                        bounds=timeline["bounds"], entities=entities))
    return result


def board_view(state, timeline_id=None):
    obs = state.get("observation") or {}
    selected = timeline_id or obs.get("current_timeline_id")
    t = next((t for t in obs.get("timelines", []) if t["id"] == selected), None)
    if t is None:
        raise GameError("Timeline unavailable. Observe first and select a listed timeline.")
    cells = {}
    for group in ("terrain", "entities"):
        for item in t[group]:
            if not item.get("active") or item.get("destroyed"):
                continue
            pos = item["position"]
            token = ("tile/" if group == "terrain" else "entity/") + item["type"]
            if group == "terrain":
                flags = [f for f in ("spike", "ice", "fragile") if item.get(f) and f != item["type"]]
                token = "+".join([token, *flags])
            cells.setdefault((pos["x"], pos["y"]), []).append(token)
    low, high = t["bounds"]["min"], t["bounds"]["max"]
    symbols = {}
    rows = []
    for y in range(high["y"], low["y"]-1, -1):
        row = []
        for x in range(low["x"], high["x"]+1):
            types = tuple(sorted(cells.get((x, y), [])))
            if types and types not in symbols:
                symbols[types] = str(len(symbols) + 1)
            row.append(symbols.get(types, "."))
        rows.append(f"{y}: " + " ".join(row))
    return {"timeline": selected, "time": t["local_time"], "bounds": t["bounds"],
            "legend": {v: list(k) for k, v in symbols.items()}, "rows_top_down": rows,
            "active_players": t["active_player_ids"], "board_hash": fingerprint(state)}


class Client:
    def __init__(self, port=8765, log_dir=None, *, board_only=False):
        self.board_only = board_only
        self.port = int(port)
        self.base = f"http://127.0.0.1:{self.port}/api/v1/"
        self.http = build_opener(ProxyHandler({}))
        self.log_dir = Path(log_dir or os.environ.get("THETA_TAS_LOG_DIR") or ROOT / "runs")

    def api(self, path, body=None):
        from freeze_snapshot import frozen_record
        try:
            snapshot = frozen_record(self.port, path) if os.name == "nt" else None
        except ValueError as error:
            raise GameError(str(error)) from error
        if snapshot is not None:
            return snapshot
        data = None if body is None else encode(body).encode()
        req = Request(self.base + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with self.http.open(req, timeout=6) as res:
                return json.load(res)
        except HTTPError as exc:
            raise GameError(f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:1000]}") from exc
        except (URLError, OSError, ValueError) as exc:
            raise GameError(f"Game API unavailable at {self.base}: {exc}") from exc

    def state(self, *, full_events=False):
        # The bridge otherwise serializes its recent event ring on every board read.
        # A future event cursor suppresses that payload, including on the first read.
        if self.board_only and not full_events:
            return self.api("state?after_event_id=2147483647")
        return self.api("state")

    def ready(self, timeout=12):
        deadline = time.monotonic() + timeout
        while True:
            state = self.state()
            if not state.get("level_instance_id"):
                raise GameError("Select a save and enter the game in the title window.")
            if state.get("observation_error"):
                raise GameError(str(state["observation_error"]))
            if not state["busy"] and not state["stale"] and state["mode"] != "transition":
                return state
            # A live modal can require a second normal game input during an operation.
            if state["ui"].get("accepts") and state["mode"] in ("dialog", "story", "collection", "paused"):
                return state
            if time.monotonic() >= deadline:
                raise GameError(f"Game has not settled: {state['mode']}, pending={state.get('active_request_id')}")
            time.sleep(.12)

    def wait(self, request_id, timeout=40):
        deadline = time.monotonic() + timeout
        while True:
            op = self.api("actions/" + quote(request_id, safe=""))
            if op["status"] == "completed":
                if op.get("outcome") == "not_consumed":
                    raise GameError(f"Game did not consume action {request_id}. Observe again.")
                return op
            if op["status"] in ("failed", "stalled") or time.monotonic() >= deadline:
                raise GameError(f"Request {request_id}: {op['status']} {op.get('error') or op.get('outcome')}. Inspect result before continuing.")
            time.sleep(.08)

    def step(self, action, *, expected_hash=None, timeout=40, recover_id=None):
        with input_lock(self.port):
            return self._step(action, expected_hash, timeout, recover_id)

    def _step(self, action, expected_hash, timeout, recover_id):
        if recover_id is None:
            before = self.ready()
        else:
            before = self.state()
            if before.get("active_request_id") != recover_id or action not in ("undo", "confirm", "pause"):
                raise GameError("Recovery target changed or action is not an advertised recovery input.")
        start = fingerprint(before)
        if expected_hash is not None and start != expected_hash:
            raise GameError(f"Board differs before {action}: expected {expected_hash}, got {start}")
        if action not in before["ui"]["accepts"]:
            raise GameError(f"{action} unavailable in {before['mode']}. Accepted: {before['ui']['accepts']}")
        key = uuid.uuid4().hex
        body = dict(request_id=key, level_instance_id=before["level_instance_id"],
                    context_id=before["context_id"], action=action)
        folder = self.log_dir / before["session_id"]
        folder.mkdir(parents=True, exist_ok=True)
        log = folder / f"{time.time_ns()}-{key}.jsonl"
        with log.open("x", encoding="utf-8") as out:
            def append(row):
                out.write(encode(row) + "\n")
                out.flush()
            append(dict(stage="submit", before=start, request=body))
            try:
                self.api("actions", body)
                op = self.wait(key, timeout)
                append(dict(stage="ack", outcome=op["outcome"]))
                after = self.ready()
                record = dict(action=action, before=start, after=fingerprint(after), outcome=op["outcome"])
                append(dict(stage="settled", **record))
                return record, after
            except GameError as exc:
                append(dict(stage="error", message=str(exc)))
                raise GameError(f"{exc} Request ID: {key}; journal: {log}") from exc

    def history(self, timeline, start=None, end=None):
        state = self.state()
        query = {"level_instance_id": state["level_instance_id"]}
        if start is not None:
            query["from_time"] = start
        if end is not None:
            query["to_time"] = end
        return self.api("timelines/" + quote(timeline, safe="") + "/history?" + urlencode(query))


def read_actions(path, valid):
    actions = []
    level = None
    for n, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        fields = line.partition("#")[0].split()
        if not fields:
            continue
        if fields[0] == "level" and len(fields) == 2 and not actions and level is None:
            level = fields[1]
            continue
        if len(fields) > 2 or fields[0] not in valid:
            raise GameError(f"{path}:{n}: expected a supported action and optional count")
        count = int(fields[1]) if len(fields) == 2 else 1
        if not 1 <= count <= 10000 or len(actions) + count > 100000:
            raise GameError(f"{path}:{n}: repeat out of range")
        actions.extend([fields[0]] * count)
    if not actions:
        raise GameError("TAS is empty")
    return level, actions


def play(client, script, destination):
    level, actions = read_actions(script, client.api("describe")["actions"])
    state = client.ready()
    if level and level != str(state["observation"]["level_id"]):
        raise GameError(f"TAS requires level {level}; current level is {state['observation']['level_id']}")
    # Reserve the file before touching the game. Only completed movies have an end record.
    with destination.open("x", encoding="utf-8") as f:
        def write(row):
            f.write(encode(row) + "\n")
            f.flush()
        write({"format": VERSION, "start": fingerprint(state), "level": state["observation"]["level_id"]})
        prior = fingerprint(state)
        for i, action in enumerate(actions, 1):
            record, state = client.step(action, expected_hash=prior)
            write(record)
            prior = record["after"]
            print(f"{i}/{len(actions)} {action}: {record['outcome']}", file=sys.stderr)
        write({"end": prior, "steps": len(actions)})
    return {"movie": str(destination), "steps": len(actions), "end": prior}


def replay(client, path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()]
    if len(rows) < 3 or rows[0].get("format") != VERSION or rows[-1].get("steps") != len(rows)-2:
        raise GameError("Incomplete or unsupported movie")
    expected = rows[0]["start"]
    valid = client.api("describe")["actions"]
    for i, row in enumerate(rows[1:-1], 1):
        if row.get("action") not in valid or row.get("before") != expected or not row.get("after"):
            raise GameError(f"Invalid movie step {i}")
        expected = row["after"]
    if expected != rows[-1].get("end"):
        raise GameError("Invalid movie end")
    for i, row in enumerate(rows[1:-1], 1):
        actual, _ = client.step(row["action"], expected_hash=row["before"])
        if actual != row:
            raise GameError(f"Replay diverged after step {i}: {actual}")
    return {"verified_steps": len(rows)-2, "end": expected}


def export_journal(folder, destination, first=None, last=None):
    files = sorted(p for p in folder.glob("*.jsonl")
                   if (not first or p.name >= first) and (not last or p.name <= last))
    if not files:
        raise GameError("No action journals in selected range")
    records = []
    for file in files:
        rows = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
        if not rows or rows[-1].get("stage") != "settled":
            raise GameError(f"Unsettled action in {file.name}; select a completed range")
        row = {k: rows[-1][k] for k in ("action", "before", "after", "outcome")}
        if records and records[-1]["after"] != row["before"]:
            raise GameError(f"Board changed between actions before {file.name}; export separate ranges")
        records.append(row)
    with destination.open("x", encoding="utf-8") as out:
        for row in [{"format": VERSION, "start": records[0]["before"]}, *records,
                    {"end": records[-1]["after"], "steps": len(records)}]:
            out.write(encode(row) + "\n")
    return {"movie": str(destination), "steps": len(records)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("health", "describe"):
        sub.add_parser(name)
    sub.add_parser("state").add_argument("--full", action="store_true")
    sub.add_parser("board").add_argument("timeline", nargs="?")
    step = sub.add_parser("step")
    step.add_argument("action")
    step.add_argument("--expected-hash")
    step.add_argument("--recover-id", help="Explicitly recover this active request using an advertised action")
    h = sub.add_parser("history")
    h.add_argument("timeline")
    h.add_argument("--start", type=int)
    h.add_argument("--end", type=int)
    sub.add_parser("result").add_argument("request_id")
    p = sub.add_parser("play")
    p.add_argument("script", type=Path)
    p.add_argument("--record", type=Path, required=True)
    sub.add_parser("replay").add_argument("movie", type=Path)
    ex = sub.add_parser("export")
    ex.add_argument("folder", type=Path)
    ex.add_argument("--record", type=Path, required=True)
    ex.add_argument("--first", help="Inclusive first journal filename")
    ex.add_argument("--last", help="Inclusive last journal filename")
    args = parser.parse_args()
    c = Client(args.port, board_only=True)
    if args.cmd in ("health", "describe"):
        result = c.api(args.cmd)
    elif args.cmd == "state":
        state = c.state(full_events=args.full)
        result = state if args.full else compact(state)
    elif args.cmd == "board":
        result = board_view(c.state(), args.timeline)
    elif args.cmd == "step":
        rec, state = c.step(args.action, expected_hash=args.expected_hash, recover_id=args.recover_id)
        result = dict(record=rec, state=compact(state))
    elif args.cmd == "history":
        result = c.history(args.timeline, args.start, args.end)
    elif args.cmd == "result":
        result = c.api("actions/" + quote(args.request_id, safe=""))
    elif args.cmd == "play":
        result = play(c, args.script, args.record)
    elif args.cmd == "export":
        result = export_journal(args.folder, args.record, args.first, args.last)
    else:
        result = replay(c, args.movie)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (GameError, OSError, ValueError, KeyError) as exc:
        sys.exit(str(exc))
