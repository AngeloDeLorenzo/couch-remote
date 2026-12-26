"""Exercise the actual Remote v2 transport with two independent local TLS peers."""

import asyncio
import hashlib
import ssl
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from androidtvremote2.exceptions import ConnectionClosed
from androidtvremote2.polo_pb2 import OuterMessage
from androidtvremote2.remotemessage_pb2 import RemoteKeyCode, RemoteMessage
from test_regression import Isolated, cli

from couch_remote.session import Session


class Protocol(Isolated, unittest.IsolatedAsyncioTestCase):
    async def endpoint(self, name):
        device = cli.put_device(name, "127.0.0.1")
        await cli.ensure_cert(cli.remote_for(device))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(device["cert"], device["key"])
        der = ssl.PEM_cert_to_DER_cert(Path(device["cert"]).read_text())
        config = cli.load_config()
        config["devices"][name]["peer_sha256"] = hashlib.sha256(der).hexdigest()
        cli.save_config(config)
        messages = asyncio.Queue()
        connections = []

        async def handler(reader, writer):
            connections.append(writer)
            start = RemoteMessage()
            start.remote_start.started = True
            writer.write(bytes([start.ByteSize()]) + start.SerializeToString())
            try:
                while True:
                    length = (await reader.readexactly(1))[0]
                    msg = RemoteMessage.FromString(await reader.readexactly(length))
                    messages.put_nowait(msg)
            except (asyncio.IncompleteReadError, ConnectionError):
                pass
            finally:
                writer.close()

        server = await asyncio.start_server(handler, "127.0.0.1", 0, ssl=ctx)
        self.addCleanup(server.close)
        return cli.get_device(), server.sockets[0].getsockname()[1], messages, connections

    async def test_real_transport(self):
        endpoints = [await self.endpoint(n) for n in ("A", "B")]
        factory = cli.remote_for
        session = Session()
        try:
            for device, port, messages, connections in endpoints:
                cli.set_default(device["name"])

                def create(profile, port=port):
                    tv = factory(profile)
                    tv._api_port = port
                    return tv

                with patch.object(cli, "remote_for", side_effect=create):
                    start = time.monotonic()
                    await session.execute(device, ["mute"], start + 10)
                    first = await asyncio.wait_for(messages.get(), 2)
                    self.assertEqual(first.remote_key_inject.key_code, RemoteKeyCode.KEYCODE_VOLUME_MUTE)
                    hot = time.monotonic()
                    for i in range(10):
                        await session.execute(device, [str(i)], start + 10)
                        msg = await asyncio.wait_for(messages.get(), 2)
                        self.assertEqual(msg.remote_key_inject.key_code, RemoteKeyCode.Value("KEYCODE_" + str(i)))
                    elapsed = time.monotonic() - hot
                    print(
                        f"Loopback {device['name']} first {(hot - start) * 1000:.1f} ms, 10 keys {elapsed * 1000:.1f} ms"
                    )
                    await session.execute(device, ["text", "  è台  "], start + 10)
                    msg = await asyncio.wait_for(messages.get(), 2)
                    self.assertEqual(msg.remote_ime_batch_edit.edit_info[0].text_field_status.value, "  è台  ")
                    self.assertEqual(len(connections), 1)
        finally:
            session.disconnect()
            await asyncio.sleep(0.05)

    async def test_pairing_interrupted_over_tls(self):
        original = cli.put_device("Sala", "127.0.0.1")
        await cli.ensure_cert(cli.remote_for(original))
        cli.put_device("Cucina", "127.0.0.2")
        before = cli.DEVICES.read_bytes()
        files = {path: path.read_bytes() for path in cli.BASE.rglob("*.pem")}
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(original["cert"], original["key"])
        factory = cli.remote_for

        for interrupt in ("disconnect", "cancel"):
            done = asyncio.get_running_loop().create_future()
            prompted = asyncio.Event()

            async def handler(reader, writer, mode=interrupt, finished=done):
                try:
                    for reply in ("pairing_request_ack", "options", "configuration_ack"):
                        length = (await reader.readexactly(1))[0]
                        await reader.readexactly(length)
                        if mode == "disconnect":
                            break
                        response = OuterMessage(protocol_version=2, status=OuterMessage.Status.STATUS_OK)
                        getattr(response, reply).SetInParent()
                        writer.write(bytes([response.ByteSize()]) + response.SerializeToString())
                        await writer.drain()
                    if mode == "cancel":
                        await reader.read()
                finally:
                    writer.close()
                    finished.set_result(True)

            async def prompt(event=prompted):
                event.set()
                await asyncio.Future()

            server = await asyncio.start_server(handler, "127.0.0.1", 0, ssl=ctx)
            port = server.sockets[0].getsockname()[1]

            def create(device, port=port):
                tv = factory(device)
                tv._pair_port = port
                return tv

            async with server, asyncio.timeout(6):
                with patch.object(cli, "remote_for", side_effect=create):
                    task = asyncio.create_task(cli.pair_device("Sala", "127.0.0.1", prompt=prompt))
                    if interrupt == "cancel":
                        await prompted.wait()
                        task.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await task
                    else:
                        with self.assertRaises(ConnectionClosed):
                            await task
                        self.assertFalse(prompted.is_set())
                    await done
            self.assertEqual(cli.DEVICES.read_bytes(), before)
            self.assertEqual({p: p.read_bytes() for p in cli.BASE.rglob("*.pem")}, files)
