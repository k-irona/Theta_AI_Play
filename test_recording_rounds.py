"""Exercise two recording rounds without connecting to a game or OBS."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import Mock, patch

import win32event
import freeze_player as fp
from hud import Feed


class RoundTest(unittest.TestCase):
    def test_two_rounds(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = Mock()
            target.held = False
            target.process = win32event.CreateEvent(None, True, False, None)
            self.addCleanup(target.process.Close)
            target.hold.side_effect = lambda enabled: setattr(target, "held", enabled)
            state = dict(level_instance_id="instance", context_id="context", mode="playing",
                         observation={"level_id": "0-0"})
            client = Mock()
            client.api.side_effect = lambda path: {"session_id":"session"} if path == "health" else {"actions":["up"]}
            client._step.return_value = ({"outcome":"applied"}, state)
            recorder = Mock()
            recorder.started = False
            recorder.resume.side_effect = lambda: setattr(recorder, "started", True)
            def finish():
                recorder.started = False
                return str(root / f"round-{recorder.finish.call_count}.mkv")
            recorder.finish.side_effect = finish
            publish = fp.publish
            def acknowledge(path, value):
                publish(path, value)
                if path.name == "hud-live.json" and value["barrier"]:
                    (root / "hud-painted.txt").write_text(value["ticket"], encoding="ascii")
            with patch.object(fp, "folder", return_value=root), patch.object(fp, "Client", return_value=client), \
                 patch.object(fp, "GameHold", return_value=target), patch.object(fp, "stable", return_value=state), \
                 patch.object(fp, "publish", side_effect=acknowledge), patch("host.publish"), \
                 patch("obs_recorder.Recorder", return_value=recorder):
                port = 31876
                thread = Thread(target=fp.serve, args=(port,True,True), daemon=True)
                thread.start()
                for _ in range(100):
                    if (root/"hud-live.json").exists(): break
                    time.sleep(.02)
                def call(op, expected_hash=None):
                    return fp.request(port, op, ["up"] if op=="batch" else None, expected_hash, "计划")
                try:
                    key = call("status")["board_hash"]
                    self.assertFalse(call("status")["recording_enabled"])
                    self.assertFalse(call("record","wrong")["ok"])
                    self.assertTrue(call("batch",key)["ok"])
                    recorder.resume.assert_not_called()
                    for number in (1,2):
                        self.assertTrue(call("record",key)["recording_enabled"])
                        self.assertTrue(call("batch",key)["frozen"])
                        self.assertTrue(call("batch",key)["ok"])
                        end = call("finish")
                        self.assertFalse(end["recording_enabled"])
                        self.assertTrue(end["frozen"])
                        self.assertEqual(end["output"],str(root / f"round-{number}.mkv"))
                        self.assertEqual(call("finish")["output"],end["output"])
                        self.assertTrue(call("batch",key)["ok"])
                        self.assertEqual(recorder.resume.call_count,2*number)
                finally:
                    call("off")
                    thread.join(3)
                self.assertFalse(thread.is_alive())

    def test_hud_reply_is_addressed_to_main(self):
        feed = Mock(dialogue=True,value=[("12:00:00","reply","本轮结束")])
        self.assertEqual(list(Feed.lines(feed))[0][1],"Player->Main：")


if __name__ == "__main__":
    unittest.main()
