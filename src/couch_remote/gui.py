#!/usr/bin/env python3
import asyncio
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

from . import cli
from .session import Worker

PACKAGE = "Snap" if os.getenv("SNAP") else "Flatpak" if Path("/.flatpak-info").exists() else "Python"


def cli_command():
    return [sys.executable, "-m", "couch_remote"]


def limit(label):
    label.set_ellipsize(Pango.EllipsizeMode.END)
    label.set_max_width_chars(52)


class Remote(Gtk.Window):
    def __init__(self):
        super().__init__(title=f"Couch Remote {cli.VERSION} · {PACKAGE}")
        self.set_border_width(16)
        self.set_resizable(False)
        self.get_style_context().add_class("remote-window")
        self.load_css()

        self.commands = Worker()
        self.connect("destroy", lambda *_: self.commands.close())

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.get_style_context().add_class("remote-shell")
        self.add(root)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header.get_style_context().add_class("remote-header")
        root.pack_start(header, False, False, 0)
        self.device_label = Gtk.Label()
        limit(self.device_label)
        self.device_label.set_xalign(0)
        self.device_label.get_style_context().add_class("device-label")
        header.pack_start(self.device_label, True, True, 0)
        settings = Gtk.Button(label="⚙")
        self.settings = settings
        settings.get_accessible().set_name("TV Setup")
        settings.set_size_request(42, 34)
        settings.get_style_context().add_class("remote-button")
        settings.get_style_context().add_class("icon-button")
        settings.connect("clicked", self.open_settings)
        header.pack_start(settings, False, False, 0)

        columns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        root.pack_start(columns, False, False, 0)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        left.set_size_request(286, -1)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right.set_size_request(286, -1)
        columns.pack_start(left, False, False, 0)
        columns.pack_start(right, False, False, 0)

        top = self.grid(spacing=8, homogeneous=True)
        left.pack_start(top, False, False, 0)
        self.add_button(top, "⏻", ["power"], 0, 0, style="power-button")
        self.add_button(top, "Input", ["input"], 1, 0, style="secondary-button")
        self.add_button(top, "TV", ["tv"], 2, 0, style="secondary-button")

        numbers = self.grid(spacing=8, homogeneous=True)
        left.pack_start(numbers, False, False, 0)
        labels = (
            ("1", "1"),
            ("2", "2"),
            ("3", "3"),
            ("4", "4"),
            ("5", "5"),
            ("6", "6"),
            ("7", "7"),
            ("8", "8"),
            ("9", "9"),
            ("LANG", "language"),
            ("0", "0"),
            ("SUB", "subtitle"),
        )
        for index, (label, key) in enumerate(labels):
            self.add_button(numbers, label, [key], index % 3, index // 3, height=44, style="number-button")

        home = self.grid(spacing=7, homogeneous=True)
        left.pack_start(home, False, False, 0)
        self.add_button(home, "⌂", ["home"], 0, 0, width=286, height=48, style="home-button", colspan=3)

        dpad = self.grid(spacing=7, homogeneous=True)
        left.pack_start(dpad, False, False, 0)
        self.add_button(dpad, "Guide", ["guide"], 0, 0)
        self.add_button(dpad, "▲", ["up"], 1, 0, style="dpad-button")
        self.add_button(dpad, "Info", ["info"], 2, 0)
        self.add_button(dpad, "◀", ["left"], 0, 1, style="dpad-button")
        self.add_button(dpad, "OK", ["ok"], 1, 1, style="ok-button")
        self.add_button(dpad, "▶", ["right"], 2, 1, style="dpad-button")
        self.add_button(dpad, "Back", ["back"], 0, 2)
        self.add_button(dpad, "▼", ["down"], 1, 2, style="dpad-button")
        self.add_button(dpad, "Exit", ["exit"], 2, 2)

        rocker = self.grid(spacing=8, homogeneous=True)
        right.pack_start(rocker, False, False, 0)
        self.add_button(rocker, "+\nV", ["volume_up"], 0, 0, rowspan=2, height=82)
        self.add_button(rocker, "Mute", ["mute"], 1, 0)
        self.add_button(rocker, "P\n▲", ["channel_up"], 2, 0, rowspan=2, height=82)
        self.add_button(rocker, "SUB", ["subtitle"], 1, 1)
        self.add_button(rocker, "-\nV", ["volume_down"], 0, 2, rowspan=2, height=82)
        self.add_button(rocker, "Guide", ["guide"], 1, 2)
        self.add_button(rocker, "P\n▼", ["channel_down"], 2, 2, rowspan=2, height=82)
        self.add_button(rocker, "Info", ["info"], 1, 3)

        media = self.grid(spacing=7, homogeneous=True)
        right.pack_start(media, False, False, 0)
        self.add_button(media, "◀◀", ["rewind"], 0, 0, width=66, style="media-button")
        self.add_button(media, "▶", ["play"], 1, 0, width=66, style="play-button")
        self.add_button(media, "Ⅱ", ["pause"], 2, 0, width=66, style="media-button")
        self.add_button(media, "▶▶", ["fast_forward"], 3, 0, width=66, style="media-button")
        self.add_button(media, "●", ["record"], 0, 1, width=66, style="record-button")
        self.add_button(media, "■", ["stop"], 1, 1, width=66, style="media-button")
        self.add_button(media, "TXT", ["teletext"], 2, 1, width=66, style="media-button", colspan=2)

        apps = self.grid(spacing=8, homogeneous=True)
        right.pack_start(apps, False, False, 0)
        self.add_button(apps, "Netflix", ["launch", "netflix"], 0, 0, style="app-button")
        self.add_button(apps, "YouTube", ["launch", "youtube"], 1, 0, style="youtube-button")
        self.add_button(apps, "Prime", ["launch", "prime"], 2, 0, style="prime-button")

        utility = self.grid(spacing=8, homogeneous=True)
        right.pack_start(utility, False, False, 0)
        self.add_button(utility, "Menu", ["menu"], 0, 0)
        self.add_button(utility, "Search", ["search"], 1, 0)
        self.add_button(utility, "Keyboard", ["keyboard"], 2, 0)

        colors = self.grid(spacing=7, homogeneous=True)
        right.pack_start(colors, False, False, 0)
        self.add_button(colors, "", ["red"], 0, 0, width=66, style="red-button", height=30)
        self.add_button(colors, "", ["green"], 1, 0, width=66, style="green-button", height=30)
        self.add_button(colors, "", ["yellow"], 2, 0, width=66, style="yellow-button", height=30)
        self.add_button(colors, "", ["blue"], 3, 0, width=66, style="blue-button", height=30)

        self.status = Gtk.Label(label="Ready")
        self.status.get_style_context().add_class("status-label")
        root.pack_start(self.status, False, False, 0)
        limit(self.status)
        self.refresh_device_label()

    def grid(self, spacing=6, homogeneous=False):
        grid = Gtk.Grid(column_spacing=spacing, row_spacing=spacing)
        grid.set_column_homogeneous(homogeneous)
        grid.set_row_homogeneous(False)
        grid.get_style_context().add_class("button-cluster")
        return grid

    def add_button(self, grid, label, args, col, row, width=86, height=40, style=None, colspan=1, rowspan=1):
        button = Gtk.Button(label=label)
        button.get_accessible().set_name(args[-1].replace("_", " ").title())
        button.set_tooltip_text(button.get_accessible().get_name())
        button.set_size_request(width, height)
        button.get_style_context().add_class("remote-button")
        if style:
            button.get_style_context().add_class(style)
        button.connect("clicked", lambda _button: self.run_tv(args))
        grid.attach(button, col, row, colspan, rowspan)
        return button

    def load_css(self):
        css = b"""
        window.remote-window {
            background: #0f1115;
        }
        box.remote-shell {
            background: linear-gradient(to bottom, #252832, #151820 58%, #101218);
            border: 1px solid #07080a;
            border-radius: 18px;
            padding: 14px;
            box-shadow:
                inset 0 1px rgba(255,255,255,0.10),
                inset 0 -1px rgba(0,0,0,0.65),
                0 12px 28px rgba(0,0,0,0.42);
        }
        box.remote-header {
            padding: 0 2px 2px 2px;
        }
        grid.button-cluster {
            background: transparent;
            border: none;
            padding: 0;
            box-shadow: none;
        }
        button.remote-button {
            background: linear-gradient(to bottom, #3a3e47, #252932);
            border: 1px solid #050609;
            border-radius: 9px;
            color: #f3f4f6;
            font-weight: 600;
            padding: 4px 6px;
            text-shadow: none;
            box-shadow:
                inset 0 1px rgba(255,255,255,0.16),
                inset 0 -1px rgba(0,0,0,0.38),
                0 3px 6px rgba(0,0,0,0.48);
        }
        button.remote-button:hover {
            background: linear-gradient(to bottom, #444956, #2b303a);
        }
        button.remote-button:active {
            background: linear-gradient(to bottom, #20242c, #303540);
            box-shadow:
                inset 0 2px 5px rgba(0,0,0,0.58),
                inset 0 1px rgba(255,255,255,0.04);
        }
        button.power-button {
            background: linear-gradient(to bottom, #e52431, #99121b);
            color: white;
            font-size: 20px;
            box-shadow:
                inset 0 1px rgba(255,255,255,0.22),
                inset 0 -1px rgba(0,0,0,0.35),
                0 2px 5px rgba(143, 13, 23, 0.45);
        }
        button.secondary-button {
            background: linear-gradient(to bottom, #30343d, #20242b);
        }
        button.number-button {
            background: linear-gradient(to bottom, #3a3f48, #282d35);
            font-size: 13px;
            border-radius: 8px;
        }
        button.icon-button {
            font-size: 16px;
            padding: 0;
        }
        button.home-button {
            background: linear-gradient(to bottom, #313741, #20252e);
            border-radius: 10px;
            font-size: 28px;
            padding: 0;
        }
        button.dpad-button {
            background: linear-gradient(to bottom, #454b57, #2d333d);
            font-size: 20px;
        }
        button.ok-button {
            background: linear-gradient(to bottom, #2380df, #145199);
            border-radius: 22px;
            font-size: 17px;
            box-shadow:
                inset 0 1px rgba(255,255,255,0.22),
                inset 0 -1px rgba(0,0,0,0.42),
                0 2px 6px rgba(20, 81, 153, 0.45);
        }
        button.media-button {
            background: linear-gradient(to bottom, #333842, #222731);
            font-size: 17px;
        }
        button.play-button {
            background: linear-gradient(to bottom, #2f9468, #1c5f42);
            font-size: 18px;
        }
        button.app-button {
            background: linear-gradient(to bottom, #ffffff, #dce0e6);
            color: #c8102e;
        }
        button.youtube-button {
            background: linear-gradient(to bottom, #f02b33, #b9131a);
            color: white;
        }
        button.prime-button {
            background: linear-gradient(to bottom, #0aa6ff, #006ed3);
            color: white;
        }
        button.record-button {
            background: linear-gradient(to bottom, #333842, #222731);
            color: #f44336;
            font-size: 18px;
        }
        button.red-button { background: linear-gradient(to bottom, #ee3038, #b9141c); }
        button.green-button { background: linear-gradient(to bottom, #22c069, #0b7e43); }
        button.yellow-button { background: linear-gradient(to bottom, #ffe567, #e1b80f); color: #171717; }
        button.blue-button { background: linear-gradient(to bottom, #35a2ff, #1168bc); }
        label.status-label {
            background: #c4ceae;
            border: 1px solid #24271f;
            border-radius: 6px;
            color: #1f231a;
            font-family: monospace;
            font-size: 14px;
            letter-spacing: 1px;
            min-height: 20px;
            padding: 6px 10px;
            box-shadow:
                inset 0 2px 4px rgba(0,0,0,0.45),
                inset 0 -1px rgba(255,255,255,0.08);
        }
        label.device-label {
            color: #f6f7f9;
            font-weight: 700;
            font-size: 14px;
            text-shadow: 0 1px rgba(0,0,0,0.75);
        }
        entry {
            background: linear-gradient(to bottom, #2a2e36, #1f232b);
            border: 1px solid #090a0c;
            border-radius: 8px;
            color: #f3f4f6;
            padding: 6px 8px;
            box-shadow: inset 0 1px 3px rgba(0,0,0,0.55);
        }
        """
        provider = Gtk.CssProvider()
        provider.load_from_data(css)
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def refresh_device_label(self):
        self.target = None
        try:
            config = cli.load_config()
            self.target = config["devices"].get(config.get("default"))
            self.device_label.set_text(self.target["name"] if self.target else "No TV")
            self.set_status("Ready" if self.target else "Set up a TV to begin")
        except (ValueError, OSError):
            self.device_label.set_text("Profile error")
            self.set_status("Check devices.json and backup")
        self.settings.set_label("⚙" if self.target else "Set up TV")

    def set_status(self, text):
        self.status.set_text(text)
        self.status.set_tooltip_text(text)
        return False

    def run_tv(self, args):
        if not self.target:
            self.open_settings()
            return
        if args == ["keyboard"]:
            self.open_keyboard()
            return
        self.set_status("Sending…")
        self.commands.submit(self.target, tuple(args), lambda msg: GLib.idle_add(self.set_status, msg))

    def open_keyboard(self):
        dialog = KeyboardDialog(self)
        response = dialog.run()
        text = dialog.text()
        dialog.destroy()
        if response == Gtk.ResponseType.OK and text:
            self.run_tv(["text", text])

    def run_tv_capture(self, args):
        try:
            return subprocess.run([*cli_command(), *args], text=True, capture_output=True, timeout=30, check=False)
        except (OSError, subprocess.TimeoutExpired, UnicodeError):
            return subprocess.CompletedProcess(args, 1, "", "Operation unavailable or timed out")

    def open_settings(self, *_args):
        dialog = SettingsDialog(self)
        dialog.run()
        dialog.destroy()
        self.refresh_device_label()


class SettingsDialog(Gtk.Dialog):
    def __init__(self, parent):
        super().__init__(title="TV Setup", transient_for=parent, flags=0)
        self.set_default_size(680, 420)
        self.parent = parent
        self.add_button("Close", Gtk.ResponseType.CLOSE)

        area = self.get_content_area()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_border_width(10)
        area.add(box)

        actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.pack_start(actions, False, False, 0)

        setup_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.pack_start(setup_actions, False, False, 0)
        self.scan_button = Gtk.Button(label="Scan Network")
        self.scan_button.connect("clicked", self.on_scan)
        setup_actions.pack_start(self.scan_button, False, False, 0)
        self.pair_button = Gtk.Button(label="Pair Selected")
        self.pair_button.connect("clicked", self.on_pair)
        setup_actions.pack_start(self.pair_button, False, False, 0)
        self.add_button = Gtk.Button(label="Add Manually")
        self.add_button.connect("clicked", self.on_add_manual)
        setup_actions.pack_start(self.add_button, False, False, 0)
        self.use_button = Gtk.Button(label="Use Selected")
        self.use_button.connect("clicked", self.on_use)
        setup_actions.pack_start(self.use_button, False, False, 0)
        self.remove_button = Gtk.Button(label="Remove")
        self.remove_button.connect("clicked", self.on_remove)
        setup_actions.pack_start(self.remove_button, False, False, 0)

        tools_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.pack_start(tools_actions, False, False, 0)
        self.wake_button = Gtk.Button(label="Wake LAN")
        self.wake_button.connect("clicked", self.on_wake)
        tools_actions.pack_start(self.wake_button, False, False, 0)
        self.test_button = Gtk.Button(label="Test Keys")
        self.test_button.connect("clicked", self.on_test_keys)
        tools_actions.pack_start(self.test_button, False, False, 0)
        self.diagnostics_button = Gtk.Button(label="Diagnostics")
        self.diagnostics_button.connect("clicked", self.on_diagnostics)
        tools_actions.pack_start(self.diagnostics_button, False, False, 0)

        self.closed = False
        self.pair_task = None
        self.wake_task = None
        self.connect("destroy", self.shutdown)
        old_log = cli.BASE / "tv-gui.log"
        if old_log.is_file():
            clear = Gtk.Button(label="Delete old keyboard log…")
            clear.connect("clicked", self.delete_log, old_log)
            tools_actions.pack_start(clear, False, False, 0)
        self.store = Gtk.ListStore(str, str, str, str, bool, object)
        self.view = Gtk.TreeView(model=self.store)
        for index, title in enumerate(("Name", "Backend", "IP", "MAC", "Saved")):
            renderer = Gtk.CellRendererText()
            column = Gtk.TreeViewColumn(title, renderer, text=index)
            column.set_expand(index == 0)
            self.view.append_column(column)
        self.view.get_selection().set_mode(Gtk.SelectionMode.SINGLE)
        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.add(self.view)
        box.pack_start(scroll, True, True, 0)

        self.status = Gtk.Label(label="Ready")
        self.status.set_xalign(0)
        box.pack_start(self.status, False, False, 0)
        limit(self.status)
        self.view.get_selection().connect("changed", self.selection_changed)
        self.load_saved()
        self.selection_changed()
        self.show_all()

    def set_status(self, text):
        self.status.set_text(text)

    def shutdown(self, *_):
        self.closed = True
        if self.pair_task:
            self.pair_task.cancel()
        if self.wake_task:
            self.wake_task.cancel()

    def confirm(self, message):
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, text=message, buttons=Gtk.ButtonsType.OK_CANCEL)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        result = dialog.run()
        dialog.destroy()
        return result == Gtk.ResponseType.OK

    def delete_log(self, button, path):
        if self.confirm("Delete the old local log? It may contain text sent to your TV."):
            try:
                path.unlink(missing_ok=True)
                button.hide()
            except OSError:
                self.set_status("Cannot remove old log")

    def load_saved(self):
        self.store.clear()
        try:
            config = cli.load_config()
        except (ValueError, OSError):
            self.set_status("Profile error. Check devices.json and backup.")
            return
        for name, device in config["devices"].items():
            label = f"{name} *" if name == config["default"] else name
            self.store.append([label, device["backend"], device["host"], device.get("mac", ""), True, device])

    def selected(self, saved=True):
        model, it = self.view.get_selection().get_selected()
        if it is None or (saved and not model[it][4]):
            return None
        return model[it][5]

    def selection_changed(self, *_):
        for button in (
            self.use_button,
            self.remove_button,
            self.test_button,
            self.diagnostics_button,
        ):
            button.set_sensitive(bool(self.selected()))
        self.wake_button.set_sensitive(bool(self.selected()) and not self.wake_task)
        self.pair_button.set_sensitive(bool(self.selected(False)) and not self.pair_task)

    def on_scan(self, *_args):
        self.scan_button.set_sensitive(False)
        self.set_status("Scanning...")
        threading.Thread(target=self.scan_worker, daemon=True).start()

    def scan_worker(self):
        result = self.parent.run_tv_capture(["scan", "--json"])
        GLib.idle_add(self.apply_scan, result)

    def apply_scan(self, result):
        if self.closed:
            return False
        self.scan_button.set_sensitive(True)
        if result.returncode != 0:
            self.set_status(result.stderr.strip() or "Scan failed")
            return False
        self.load_saved()
        saved_hosts = {row[2]: row[5] for row in self.store}
        count = 0
        try:
            found = json.loads(result.stdout)
        except ValueError:
            self.set_status("Invalid scan response")
            return False
        for item in found:
            host, mac = item["host"], item.get("mac", "")
            saved = saved_hosts.get(host)
            if not saved:
                self.store.append([item["name"], "androidtv", host, mac, False, item])
                count += 1
            elif mac and not saved.get("mac") and self.confirm(f"Save MAC {mac} for {saved['name']} at {host}?"):
                try:
                    cli.saved_operation(saved, cli.save_mac, mac)
                    for row in self.store:
                        if row[5] == saved:
                            row[3] = mac
                            row[5] = cli.get_device(saved["name"])
                except (ValueError, OSError):
                    self.set_status("Could not save MAC. Scan again.")
                    return False
        self.set_status(f"Found {count} new devices")
        return False

    def on_add_manual(self, *_args):
        dialog = ManualDeviceDialog(self)
        response = dialog.run()
        values = dialog.values()
        dialog.destroy()
        if response != Gtk.ResponseType.OK:
            return
        if not values["name"] or not values["host"]:
            self.set_status("Name and IP are required")
            return
        try:
            cli.put_device(**values)
        except (ValueError, OSError) as exc:
            self.set_status(str(exc))
            return
        self.load_saved()
        self.parent.refresh_device_label()
        self.set_status("Profile added. Select it to pair.")

    def change_saved(self, operation):
        device = self.selected()
        if not device:
            return
        if operation is cli.remove_device and not self.confirm(
            f"Remove {device['name']} ({device['host']})? Credential files will be retained."
        ):
            return
        try:
            cli.saved_operation(device, operation)
            self.load_saved()
            self.parent.refresh_device_label()
            self.set_status("Profiles updated")
        except (ValueError, OSError) as exc:
            self.set_status(str(exc))

    def on_use(self, *_):
        self.change_saved(cli.set_default)

    def on_remove(self, *_):
        self.change_saved(cli.remove_device)

    def on_wake(self, *_):
        if self.wake_task:
            return
        device = self.selected()
        if device:
            try:
                cli.saved_operation(device, lambda _: cli.wake(device))
                self.set_status("Wake packet sent. Checking TV…")
                self.wake_button.set_sensitive(False)
                self.wake_task = asyncio.run_coroutine_threadsafe(self.check_power(device), self.parent.commands.loop)
            except (ValueError, OSError) as exc:
                self.set_status(str(exc))

    async def check_power(self, device):
        try:
            active = await cli.wait_for_power(device)
            result = "TV confirmed on" if active else "Unconfirmed. Check network standby and Wake-on-LAN."
        except (ValueError, OSError):
            result = "Wake sent. Check connection in Diagnostics."
        GLib.idle_add(self.after_wake, device, result)

    def after_wake(self, device, result):
        self.wake_task = None
        if not self.closed:
            self.selection_changed()
            if self.selected() == device:
                self.set_status(result)
        return False

    def on_pair(self, *_):
        device = self.selected(False)
        if not device or self.pair_task:
            return
        try:
            previous = cli.load_config()["devices"].get(device["name"])
        except (ValueError, OSError):
            self.set_status("Profile error")
            return
        if previous != self.selected():
            self.set_status("Name already used or profile changed. Add with a unique name.")
            return
        if previous and not self.confirm(f"Pair {device['name']} at {device['host']} with new credentials?"):
            return
        self.set_status("Starting pairing request…")
        self.pair_task = asyncio.run_coroutine_threadsafe(self.pair(device, previous), self.parent.commands.loop)
        self.selection_changed()

    async def pair(self, device, previous):
        async def prompt():
            loop = asyncio.get_running_loop()
            future = loop.create_future()

            def answer():
                if not future.done():
                    future.set_result(code)

            def ask():
                nonlocal code
                if not self.closed and not future.done():
                    code = self.ask_code()
                    loop.call_soon_threadsafe(answer)
                return False

            code = ""
            GLib.idle_add(ask)
            return await future

        try:
            await asyncio.wait_for(
                cli.pair_device(
                    device["name"], device["host"], mac=device.get("mac", ""), prompt=prompt, expected=previous
                ),
                105,
            )
        except TimeoutError:
            message = "Pairing timed out"
        except Exception:  # noqa: BLE001 - never echo pairing data
            message = "Pairing cancelled or failed. Check TV and code."
        else:
            message = "Pairing complete"
        GLib.idle_add(self.after_pair, message)

    def ask_code(self):
        dialog = Gtk.Dialog(title="Pairing Code", transient_for=self, destroy_with_parent=True, flags=0)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Pair", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(10)
        label = Gtk.Label(label="Enter the code shown on the TV:")
        label.set_xalign(0)
        entry = Gtk.Entry()
        entry.set_visibility(False)
        entry.set_activates_default(True)
        box.pack_start(label, False, False, 6)
        box.pack_start(entry, False, False, 6)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()
        timer = GLib.timeout_add_seconds(55, lambda: dialog.response(Gtk.ResponseType.CANCEL) or True)
        response = dialog.run()
        GLib.source_remove(timer)
        code = entry.get_text().strip()
        dialog.destroy()
        return code if response == Gtk.ResponseType.OK else ""

    def after_pair(self, message):
        if not self.closed:
            self.pair_task = None
            self.load_saved()
            self.parent.refresh_device_label()
            self.set_status(message)
        return False

    def on_test_keys(self, *_args):
        device = self.selected()
        if not device:
            self.set_status("Select a TV")
            return
        dialog = KeyTesterDialog(self, device)
        dialog.run()
        dialog.destroy()
        self.load_saved()

    def on_diagnostics(self, *_args):
        device = self.selected()
        if not device:
            self.set_status("Select a TV")
            return
        self.set_status("Running diagnostics...")
        threading.Thread(target=self.diagnostics_worker, args=(device,), daemon=True).start()

    def diagnostics_worker(self, device):
        device_name = device["name"]
        result = self.parent.run_tv_capture(
            ["--device", device_name, "--profile-id", cli.profile_token(device), "diagnose"]
        )
        output = result.stdout if result.returncode == 0 else result.stderr or result.stdout
        GLib.idle_add(self.show_diagnostics, device_name, output.strip() or "No output")

    def show_diagnostics(self, device_name, output):
        if self.closed:
            return False
        dialog = Gtk.Dialog(title=f"Diagnostics: {device_name}", transient_for=self, flags=0)
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.set_default_size(620, 420)
        box = dialog.get_content_area()
        box.set_border_width(10)
        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        view = Gtk.TextView()
        view.set_editable(False)
        view.set_monospace(True)
        view.get_buffer().set_text(output)
        scroll.add(view)
        box.add(scroll)
        dialog.show_all()
        dialog.run()
        dialog.destroy()
        self.set_status("Diagnostics complete")
        return False


class ManualDeviceDialog(Gtk.Dialog):
    def __init__(self, parent):
        super().__init__(title="Add TV", transient_for=parent, flags=0)
        self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.add_button("Add", Gtk.ResponseType.OK)
        self.set_default_size(360, 180)

        box = self.get_content_area()
        box.set_border_width(10)
        grid = Gtk.Grid(column_spacing=10, row_spacing=10)
        box.add(grid)

        self.name = Gtk.Entry()
        self.name.set_text("Living Room TV")
        self.host = Gtk.Entry()
        self.host.set_placeholder_text("192.168.1.50")
        self.mac = Gtk.Entry()
        self.mac.set_placeholder_text("optional, for Wake-on-LAN")

        for row, (label, widget) in enumerate((("Name", self.name), ("IP address", self.host), ("MAC", self.mac))):
            text = Gtk.Label(label=label)
            text.set_xalign(0)
            grid.attach(text, 0, row, 1, 1)
            grid.attach(widget, 1, row, 1, 1)

        self.show_all()

    def values(self):
        return {
            "name": self.name.get_text().strip(),
            "host": self.host.get_text().strip(),
            "mac": self.mac.get_text().strip(),
        }


class KeyboardDialog(Gtk.Dialog):
    def __init__(self, parent):
        super().__init__(title="Type on TV", transient_for=parent, flags=0)
        self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.add_button("Send", Gtk.ResponseType.OK)
        self.set_default_size(420, 120)

        box = self.get_content_area()
        box.set_border_width(10)
        self.entry = Gtk.Entry()
        self.entry.set_activates_default(True)
        self.entry.set_placeholder_text("Text to send to the focused TV field")
        box.pack_start(self.entry, False, False, 0)
        self.set_default_response(Gtk.ResponseType.OK)
        self.show_all()

    def text(self):
        return self.entry.get_text()


class KeyTesterDialog(Gtk.Dialog):
    ACTIONS = tuple(cli.DEFAULT_ACTION_MAP)

    def __init__(self, parent, device):
        super().__init__(title="Key Tester", transient_for=parent, flags=0)
        self.parent = parent
        self.device = device
        self.device_name = device["name"]
        self.closed = False
        self.connect("destroy", lambda *_: setattr(self, "closed", True))
        self.add_button("Close", Gtk.ResponseType.CLOSE)
        self.set_default_size(460, 420)

        area = self.get_content_area()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_border_width(10)
        area.add(box)

        hint = Gtk.Label(label="Send candidate keys. When one works, assign it to an action.")
        hint.set_xalign(0)
        box.pack_start(hint, False, False, 0)

        self.store = Gtk.ListStore(str)
        for key in cli.KEY_TEST_CANDIDATES:
            self.store.append([key])

        self.view = Gtk.TreeView(model=self.store)
        self.view.append_column(Gtk.TreeViewColumn("Key", Gtk.CellRendererText(), text=0))
        self.view.get_selection().set_mode(Gtk.SelectionMode.SINGLE)
        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.add(self.view)
        box.pack_start(scroll, True, True, 0)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.pack_start(controls, False, False, 0)
        send = self.send_button = Gtk.Button(label="Send Key")
        send.connect("clicked", self.on_send)
        controls.pack_start(send, False, False, 0)

        self.action = Gtk.ComboBoxText()
        for action in self.ACTIONS:
            self.action.append_text(action)
        self.action.set_active(0)
        controls.pack_start(self.action, True, True, 0)

        assign = Gtk.Button(label="Assign to Action")
        assign.connect("clicked", self.on_assign)
        controls.pack_start(assign, False, False, 0)

        self.status = Gtk.Label(label="Ready")
        self.status.set_xalign(0)
        box.pack_start(self.status, False, False, 0)
        self.show_all()

    def selected_key(self):
        model, tree_iter = self.view.get_selection().get_selected()
        if not tree_iter:
            return ""
        return model[tree_iter][0]

    def set_status(self, text):
        self.status.set_text(text)

    def on_send(self, *_args):
        key = self.selected_key()
        if not key:
            self.set_status("Select a key")
            return
        if self.closed:
            return
        self.set_status("Sending…")
        self.send_button.set_sensitive(False)
        threading.Thread(target=self.send_worker, args=(key,), daemon=True).start()

    def send_worker(self, key):
        result = self.parent.parent.run_tv_capture(
            ["--device", self.device_name, "--profile-id", cli.profile_token(self.device), "key", key]
        )
        GLib.idle_add(self.after_send, result.returncode)

    def after_send(self, returncode):
        if not self.closed:
            self.send_button.set_sensitive(True)
            self.set_status("Sent · TV response unconfirmed" if not returncode else "Check TV and profile")
        return False

    def on_assign(self, *_args):
        key = self.selected_key()
        action = self.action.get_active_text()
        if not key or not action:
            self.set_status("Select a key and an action")
            return
        try:
            cli.saved_operation(self.device, cli.set_action_mapping, action, [key])
            self.device = cli.get_device(self.device_name)
            self.set_status("Mapping saved")
        except (ValueError, OSError):
            self.set_status("Mapping failed. Recheck profile.")


def main():
    win = Remote()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
