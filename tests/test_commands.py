import asyncio
import contextlib
import io
import json
import os
import sys
import threading
from pathlib import Path
from unittest import mock

from test_regression import Isolated, remote

from couch_remote import cli
from couch_remote.session import Worker


class Cli(Isolated):
    def invoke(self, *args, status=0):
        with (
            mock.patch.object(sys, "argv", ["couch-remote", *args]),
            contextlib.redirect_stdout(io.StringIO()) as out,
            contextlib.redirect_stderr(io.StringIO()) as err,
        ):
            self.assertEqual(cli.main(), status)
            return out.getvalue() + err.getvalue()

    def test_profile_commands(self):
        self.assertIn(cli.VERSION, self.invoke("--version"))
        self.invoke("add", "A TV", "127.0.0.1", "AA-BB-CC-DD-EE-FF")
        self.invoke("add", "B", "tv.local")
        self.invoke("use", "A TV")
        self.assertIn("* A TV", self.invoke("devices"))
        self.invoke("map", "custom", "home", "back")
        self.assertIn("custom", self.invoke("actions"))
        self.invoke("reset-map", "custom")
        self.assertNotIn("custom", self.invoke("actions"))
        self.assertIn("VOLUME_MUTE", self.invoke("candidates"))
        self.assertIn("androidtv", self.invoke("backends"))
        d = cli.get_device()
        uid = d["credential_dir"]
        key = Path(d["key"])
        key.write_text("test")
        self.invoke("purge-credentials", uid, "--confirm", status=1)
        self.assertTrue(key.exists())
        self.invoke("remove", "A TV")
        self.assertTrue(key.exists())
        self.invoke("purge-credentials", uid, "--confirm")
        self.assertFalse(key.exists())
        self.invoke("purge-credentials", "../", "--confirm", status=1)
        self.assertEqual(cli.get_device()["name"], "B")

    def test_text_stdin_and_protocol_commands(self):
        text = "  私密 à  "
        self.invoke("add", "A", "localhost")
        tv = remote()
        self.enterContext(mock.patch.object(cli, "remote_for", return_value=tv))
        self.invoke("text", text, status=1)
        tv.send_text.assert_not_called()
        for failure in (None, ValueError(text)):
            tv.send_text.side_effect = failure
            with mock.patch.object(sys, "stdin", io.StringIO(text)):
                self.assertNotIn(text.strip(), self.invoke("text-stdin", status=int(bool(failure))))
            tv.send_text.assert_called_with(text)
        self.invoke("launch", "youtube")
        tv.send_launch_app_command.assert_called_once_with(cli.APP_LINKS["youtube"])
        self.invoke("key", "BACK")
        self.invoke("action", "vol-")
        self.invoke("ch-")
        self.assertEqual(
            tv.send_key_command.call_args_list, [mock.call(k) for k in ("BACK", "VOLUME_DOWN", "CHANNEL_DOWN")]
        )
        self.invoke("--device", "A", "--profile-id", "stale", "key", "POWER", status=1)
        self.assertEqual(tv.send_key_command.call_count, 3)

    def test_structured_scan(self):
        rows = [{"name": "TV", "host": "fe80::a%eth0", "mac": ""}]
        with mock.patch.object(cli, "scan_devices", return_value=rows):
            self.assertEqual(json.loads(self.invoke("scan", "--json")), rows)

    def test_code_pipe(self):
        read_fd, write_fd = os.pipe()
        with (
            os.fdopen(read_fd) as reader,
            os.fdopen(write_fd, "wb") as writer,
            mock.patch.object(sys, "stdin", reader),
        ):
            writer.write(b"AB1234\n")
            writer.flush()
            self.assertEqual(asyncio.run(cli.read_code()), "AB1234")

    def test_legacy_shared_path(self):
        d = cli.put_device("A", "tv")
        Path(d["key"]).write_text("old")
        config = cli.load_config()
        config["devices"]["B"] = dict(d, name="B", host="other")
        for device in config["devices"].values():
            for field in ("id", "credential_dir", "schema"):
                device.pop(field)
            device["actions"]["mute"] = "MUTE"
        cli.DEVICES.write_text(json.dumps(config))
        a, b = cli.get_device("A"), cli.get_device("B")
        self.assertNotEqual(a["id"], b["id"])
        self.assertNotEqual(a["key"], b["key"])
        self.assertEqual(Path(b["key"]).read_text(), "old")
        self.assertEqual(a["actions"]["mute"], "VOLUME_MUTE")
        cli.set_action_mapping("A", "mute", ["KEYCODE_MUTE"])
        self.assertEqual(cli.get_device("A")["actions"]["mute"], "KEYCODE_MUTE")

    def test_bounded_queue_and_shutdown(self):
        worker = Worker()
        self.addCleanup(worker.close)
        gate = threading.Event()

        async def stalled(*args):
            gate.set()
            await asyncio.sleep(10)

        messages = []
        with mock.patch.object(worker.session, "execute", side_effect=stalled):
            for _ in range(13):
                worker.submit({}, ("power",), messages.append)
            self.assertTrue(gate.wait(1))
            self.assertEqual(messages, ["Queue full. Try again."])

    def test_concurrent_replacement_rejected(self):
        previous = cli.put_device("A", "tv")
        cli.set_action_mapping("A", "subtitle", ["HOME"])
        with self.assertRaises(ValueError):
            cli.commit_pair(previous, previous)
        self.assertEqual(cli.get_device()["actions"]["subtitle"], "HOME")
