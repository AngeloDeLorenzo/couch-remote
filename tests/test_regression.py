import asyncio
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from couch_remote import cli
from couch_remote.session import Session, StaleCommand


class Isolated(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(mock.patch.dict(os.environ, {"HOME": tmp.name, "XDG_CONFIG_HOME": tmp.name}))
        for field, path in {
            "BASE": "couch-remote",
            "DEVICES": "couch-remote/devices.json",
            "LEGACY_DEVICES": "legacy",
            "LEGACY_CERT": "client",
            "LEGACY_KEY": "key",
        }.items():
            self.enterContext(mock.patch.object(cli, field, self.root / path))


def remote():
    tv = mock.Mock()
    tv.expected_peer = None
    tv._remote_message_protocol.transport = tv._transport
    tv.async_connect = mock.AsyncMock()
    tv.async_start_pairing = mock.AsyncMock()
    tv.async_finish_pairing = mock.AsyncMock()
    tv._transport.is_closing.return_value = False
    tv._pairing_message_protocol.transport.get_extra_info.return_value.getpeercert.return_value = b"tv"
    return tv


class Profiles(Isolated):
    def test_collisions_and_readd(self):
        paths = {cli.put_device(n, "tv.local")["key"] for n in ("A B", "A-B", "台", "臺")}
        self.assertEqual(len(paths), 4)
        with self.assertRaises(ValueError):
            cli.put_device("A B", "other")
        cli.remove_device("A B")
        self.assertNotIn(cli.put_device("A B", "tv")["key"], paths)

    def test_concurrent_processes(self):
        cli.put_device("A", "tv")
        children = [
            subprocess.Popen(
                [sys.executable, "-m", "couch_remote", "map", "custom" + str(i), "HOME"], stdout=subprocess.DEVNULL
            )
            for i in range(6)
        ]
        self.assertEqual([p.wait(timeout=15) for p in children], [0] * 6)
        self.assertEqual(sum(k.startswith("custom") for k in cli.get_device()["actions"]), 6)

    def test_restore(self):
        cli.put_device("A", "tv")
        cli.put_device("B", "tv2")
        cli.DEVICES.write_text("{")
        with self.assertRaises(ValueError):
            cli.load_config()
        cli.restore_backup()
        self.assertEqual(cli.get_device()["name"], "A")
        self.assertEqual(next(cli.BASE.glob("devices.json.before-*")).read_text(), "{")

    def test_legacy_config(self):
        cli.LEGACY_DEVICES.write_text(json.dumps({"default": "A", "devices": {"A": {"host": "tv"}}}))
        cli.LEGACY_KEY.write_text("test")
        device = cli.get_device()
        self.assertEqual(Path(device["key"]).read_text(), "test")
        self.assertEqual(Path(device["key"]).stat().st_mode & 0o777, 0o600)
        self.assertFalse(Path(device["cert"]).exists())

    def test_pair_transaction(self):
        cli.put_device("A", "tv", "AA-BB-CC-DD-EE-FF")
        cli.set_action_mapping("A", "extra", ["HOME", "BACK"])
        cli.put_device("B", "tv2")
        before = cli.DEVICES.read_bytes()
        original = cli.get_device("A")
        Path(original["key"]).write_text("original")
        tv = remote()

        def create(device):
            tv._certfile, tv._keyfile = device["cert"], device["key"]
            return tv

        self.enterContext(mock.patch.object(cli, "remote_for", side_effect=create))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        for code, error in (("", None), ("ABC123", cli.InvalidAuth("ABC123")), ("ABC123", TimeoutError())):
            tv.async_finish_pairing.side_effect = error
            with self.assertRaises((ValueError, TimeoutError)) as caught:
                asyncio.run(cli.pair_device("A", "tv", code))
            self.assertNotIn("ABC123", str(caught.exception))
            self.assertEqual(before, cli.DEVICES.read_bytes())
            self.assertFalse(Path(tv._keyfile).exists())
        tv.async_finish_pairing.side_effect = None
        asyncio.run(cli.pair_device("A", "tv", "ABC123"))
        current = cli.get_device()
        for field in ("mac", "macros", "id"):
            self.assertEqual(current[field], original[field])
        self.assertEqual(len(current["peer_sha256"]), 64)
        self.assertEqual(Path(original["key"]).read_text(), "original")
        for p in (cli.DEVICES, cli.BASE / "devices.json.bak", Path(current["key"]), Path(current["cert"])):
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
            self.assertEqual(p.parent.stat().st_mode & 0o777, 0o700)

    def test_mac_and_host(self):
        for addr in ("1.2.3.999", "a:b", "ab-cd-ef-12-34-56:"):
            with self.assertRaises(ValueError):
                cli.put_device("A", addr)
        d = cli.put_device("A", "fe80::1%eth0", "AA-BB-CC-DD-EE-FF")
        with mock.patch.object(cli.socket, "socket") as sock:
            cli.wake(d)
            calls = sock.return_value.__enter__.return_value.sendto.call_args_list
            self.assertEqual(len(calls), 2)
            self.assertEqual(len(calls[0].args[0]), 102)
            with self.assertRaises(ValueError):
                cli.wake(dict(d, mac="aa"))

    def test_wake_for_connected_network(self):
        adapter = mock.Mock(ips=[mock.Mock(is_IPv4=True, ip="192.0.2.65", network_prefix=26)])
        device = cli.put_device("TV", "192.0.2.93", "aa:bb:cc:dd:ee:ff")
        with (
            mock.patch("ifaddr.get_adapters", return_value=[adapter]),
            mock.patch.object(cli.socket, "socket") as sock,
        ):
            send = sock.return_value.__enter__.return_value.sendto
            send.side_effect = [OSError(), OSError(), 102, 102, OSError()]
            cli.wake(device)
            self.assertEqual(send.call_args_list[2].args[1], ("192.0.2.127", 9))
            self.assertEqual(send.call_args_list[3].args[1], ("192.0.2.127", 7))
            self.assertFalse(cli.local_broadcasts("192.0.2.2"))
            send.side_effect = OSError()
            with self.assertRaises(OSError):
                cli.wake(device)

    def test_aliases_and_macros(self):
        d = cli.put_device("A", "tv")
        for alias, key in {
            "vol-": "VOLUME_DOWN",
            "ch-": "CHANNEL_DOWN",
            "off": "SLEEP",
            "mute": "VOLUME_MUTE",
        }.items():
            self.assertEqual(cli.resolve_action(d, alias), key)
        cli.validate_keys([*cli.KEY_TEST_CANDIDATES, *cli.DEFAULT_ACTION_MAP.values(), *cli.ALIASES.values()])
        with self.assertRaises(ValueError):
            cli.set_action_mapping("A", "custom", ["HOME", "BAD_KEY"])
        cli.set_action_mapping("A", "custom", ["HOME", "BACK"])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            cli.list_actions(cli.get_device())
        self.assertIn("custom", out.getvalue())
        cli.reset_action_mapping("A", "custom")
        self.assertNotIn("custom", cli.get_device()["macros"])

    def test_scan_fallback(self):
        with (
            mock.patch.object(cli, "_scan_devices_zeroconf", side_effect=RuntimeError()),
            mock.patch.object(cli, "_scan_devices_avahi", return_value=[]) as scan,
        ):
            cli.scan_devices()
            scan.assert_called_once()

    def test_diagnostics_error(self):
        cli.put_device("A", "tv")
        with (
            mock.patch.object(cli, "tcp_check", return_value=(False, "timeout")),
            mock.patch.object(sys, "argv", ["cli", "diagnose"]),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cli.main(), 1)


class Commands(Isolated, unittest.IsolatedAsyncioTestCase):
    async def test_retry_before_dispatch_only(self):
        tv = remote()
        tv.async_connect.side_effect = [cli.CannotConnect(), None]
        with mock.patch.object(cli, "remote_for", return_value=tv):
            await cli.send_keys({}, ["POWER"])
        self.assertEqual(tv.async_connect.await_count, 2)
        tv.send_key_command.assert_called_once_with("POWER")
        tv = remote()
        tv.send_key_command.side_effect = cli.ConnectionClosed()
        with mock.patch.object(cli, "remote_for", return_value=tv), self.assertRaises(cli.ConnectionClosed):
            await cli.send_keys({}, ["POWER"])
        tv.async_connect.assert_awaited_once()
        tv.send_key_command.assert_called_once_with("POWER")
        tv = remote()
        tv.async_connect.side_effect = cli.InvalidAuth()
        with self.assertRaises(ConnectionError):
            await cli.connect_remote(tv)
        tv.async_connect.assert_awaited_once()

    async def test_wake_confirmation(self):
        tv = remote()
        tv.is_on = False
        tv._transport.get_extra_info.return_value.getpeercert.return_value = b"tv"

        def wake(key):
            self.assertEqual(key, "POWER")
            tv.is_on = True

        tv.send_key_command.side_effect = wake
        with (
            mock.patch.object(cli, "remote_for", return_value=tv),
            mock.patch.object(asyncio, "sleep", new_callable=mock.AsyncMock),
        ):
            self.assertTrue(await cli.wait_for_power({}))
            tv.send_key_command.assert_called_once_with("POWER")
            self.assertTrue(await cli.wait_for_power({}))
            tv.send_key_command.assert_called_once()
        tv.async_connect.side_effect = cli.CannotConnect()
        with mock.patch.object(cli, "remote_for", return_value=tv):
            self.assertFalse(await cli.wait_for_power({}, timeout=0.1))
        tv.send_key_command.assert_called_once()

    async def test_wake_guard(self):
        for power, identity in ((True, b"tv"), (None, b"tv"), (False, b"other")):
            first, second = remote(), remote()
            first.is_on = False
            second.is_on = power
            first._transport.get_extra_info.return_value.getpeercert.return_value = b"tv"
            second._transport.get_extra_info.return_value.getpeercert.return_value = identity
            third = remote()
            third.is_on = True
            with (
                mock.patch.object(cli, "remote_for", side_effect=[first, second, third]),
                mock.patch.object(asyncio, "sleep", new_callable=mock.AsyncMock),
            ):
                if identity == b"other":
                    with self.assertRaises(ConnectionError):
                        await cli.wait_for_power({})
                else:
                    self.assertTrue(await cli.wait_for_power({}))
            for tv in (first, second, third):
                tv.send_key_command.assert_not_called()

    async def test_no_second_power_if_delivery_uncertain(self):
        tv = remote()
        tv.is_on = False
        tv._transport.get_extra_info.return_value.getpeercert.return_value = b"tv"
        tv.send_key_command.side_effect = cli.ConnectionClosed()
        awake = remote()
        awake.is_on = True
        with (
            mock.patch.object(cli, "remote_for", side_effect=[tv, tv, tv, tv, awake]),
            mock.patch.object(asyncio, "sleep", new_callable=mock.AsyncMock),
        ):
            self.assertTrue(await cli.wait_for_power({}))
        tv.send_key_command.assert_called_once_with("POWER")

    async def test_switch_and_reconnect(self):
        d = cli.put_device("A", "tv")
        s = Session()
        a, b = remote(), remote()
        self.enterContext(mock.patch.object(cli, "remote_for", side_effect=[a, b]))
        deadline = time.monotonic() + 10
        await asyncio.gather(*(s.execute(d, [k], deadline) for k in ("power", "mute", "ch-")))
        self.assertEqual(
            a.send_key_command.call_args_list,
            [mock.call("POWER"), mock.call("VOLUME_MUTE"), mock.call("CHANNEL_DOWN")],
        )
        a.async_connect.assert_awaited_once()
        a._transport.is_closing.return_value = True
        await s.execute(d, ["home"], deadline)
        b.send_key_command.assert_called_once_with("HOME")
        with self.assertRaises(StaleCommand):
            await s.execute(d, ["power"], 0)
        cli.put_device("B", "tv2")
        with self.assertRaises(StaleCommand):
            await s.execute(d, ["power"], deadline)
        b.send_key_command.assert_called_once()

    async def test_switch_during_connect(self):
        d = cli.put_device("A", "tv")
        tv = remote()
        tv.async_connect.side_effect = lambda: cli.put_device("B", "tv2")
        with mock.patch.object(cli, "remote_for", return_value=tv), self.assertRaises(StaleCommand):
            await Session().execute(d, ["power"], time.monotonic() + 10)
        tv.send_key_command.assert_not_called()

    async def test_closed_and_invalid(self):
        tv = remote()
        with self.assertRaises(ValueError):
            await cli.dispatch(tv, {}, ["key", "HOME", "BAD_KEY"])
        tv._transport.is_closing.return_value = True
        with self.assertRaises(ConnectionError):
            await cli.dispatch(tv, {}, ["power"])
        tv.send_key_command.assert_not_called()

    async def test_changed_certificate(self):
        tv = remote()
        tv.expected_peer = "0" * 64
        tv._transport.get_extra_info.return_value.getpeercert.return_value = b"different"
        with self.assertRaises(ConnectionError):
            await cli.connect_remote(tv)
        tv.disconnect.assert_called_once()
