import json
import os
import subprocess
import sys
import time
import unittest
from unittest import mock

from test_regression import Isolated, cli, remote

if os.environ.get("DISPLAY"):
    from couch_remote import gui


def descendants(widget):
    yield widget
    if isinstance(widget, gui.Gtk.Container):
        for child in widget.get_children():
            yield from descendants(child)


def drain(done):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        while gui.Gtk.events_pending():
            gui.Gtk.main_iteration_do(False)
        if done():
            return
        time.sleep(0.01)
    raise AssertionError("GTK timeout")


@unittest.skipUnless(os.environ.get("DISPLAY"), "Run under Xvfb")
class Interface(Isolated):
    def setUp(self):
        super().setUp()
        self.window = gui.Remote()
        self.addCleanup(self.window.destroy)
        self.window.show_all()

    def test_first_run_and_buttons(self):
        w = self.window
        self.assertIn("Set up", w.status.get_text())
        self.assertIn(cli.VERSION, w.get_title())
        self.assertEqual(gui.cli_command(), [sys.executable, "-m", "couch_remote"])
        with mock.patch.object(w, "run_tv") as send:
            for button in descendants(w):
                if isinstance(button, gui.Gtk.Button):
                    self.assertTrue(button.get_accessible().get_name())
                    if button != w.settings:
                        button.clicked()
            actions = [c.args[0] for c in send.call_args_list if c.args[0] != ["keyboard"]]
            self.assertEqual(len(actions), 49)
            self.assertEqual(sum(a[0] == "launch" for a in actions), 3)
            for args in actions:
                if args[0] != "launch":
                    cli.validate_keys(cli.action_keys({}, args))
        w.set_status("x" * 175)
        self.assertLess(w.get_preferred_width().natural_width, 800)

    def test_text_privacy_and_recovery(self):
        w = self.window
        cli.put_device("A", "tv")
        w.refresh_device_label()
        text = "  私密 à" * 25 + "  "
        dialog = gui.KeyboardDialog(w)
        dialog.entry.set_text(text)
        self.assertEqual(dialog.text(), text)
        dialog.destroy()
        tv = remote()
        tv.send_text.side_effect = [ValueError(text), None]
        with mock.patch.object(cli, "remote_for", return_value=tv), mock.patch.object(subprocess, "run") as run:
            for expected in ("Delivery unknown", "Sent"):
                w.run_tv(["text", text])
                drain(lambda expected=expected: w.status.get_text().startswith(expected))
                self.assertNotIn(text.strip(), w.status.get_text())
                self.assertFalse((cli.BASE / "tv-gui.log").exists())
            run.assert_not_called()
            self.assertEqual(tv.send_text.call_args_list, [mock.call(text)] * 2)

    def test_scan_collision_and_timeout(self):
        cli.put_device("A *", "tv")
        dialog = gui.SettingsDialog(self.window)
        self.addCleanup(dialog.destroy)
        rows = [{"name": "A *", "host": "fe80::1%eth0"}, {"name": "A *", "host": "tv", "mac": "aa:bb:cc:dd:ee:ff"}]
        with mock.patch.object(dialog, "confirm", return_value=True):
            dialog.apply_scan(subprocess.CompletedProcess([], 0, json.dumps(rows), ""))
            dialog.view.get_selection().select_path(1)
            self.assertFalse(dialog.remove_button.get_sensitive())
            self.assertIsNone(dialog.selected())
            self.assertEqual(dialog.selected(False)["host"], rows[0]["host"])
            dialog.on_remove()
            dialog.on_pair()
            self.assertIsNone(dialog.pair_task)
            dialog.view.get_selection().select_path(0)
            self.assertEqual(dialog.selected()["name"], "A *")
            self.assertEqual(cli.get_device()["mac"], rows[1]["mac"])
        with mock.patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("test", 30)):
            self.assertEqual(self.window.run_tv_capture(["scan"]).returncode, 1)
        cli.DEVICES.write_text("{")
        self.window.refresh_device_label()
        self.assertEqual(self.window.device_label.get_text(), "Profile error")
