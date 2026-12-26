"""One GTK window, one ordered stream of short-lived commands."""

import asyncio
import threading
import time

from . import cli


class StaleCommand(Exception):
    pass


class Session:
    def __init__(self):
        self.remote = self.device = None
        self.serial = asyncio.Lock()

    def disconnect(self):
        remote, self.remote = self.remote, None
        if remote:
            remote.disconnect()

    async def execute(self, device, args, deadline):
        def check():
            if time.monotonic() >= deadline:
                raise StaleCommand("Command expired")
            config = cli.load_config()
            if config["default"] != device["name"] or config["devices"].get(device["name"]) != device:
                raise StaleCommand("TV changed. Refresh TV Setup.")

        async with self.serial:
            try:
                check()
                if args[0] == "wake":
                    cli.wake(device)
                    return
                if self.device != device or not self.remote or self.remote._transport.is_closing():
                    self.disconnect()
                    self.device = device
                    self.remote = cli.remote_for(device)
                    await cli.connect_remote(self.remote)
                await cli.dispatch(self.remote, device, args, check)
            except BaseException:
                self.disconnect()
                raise


class Worker:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.slots = threading.BoundedSemaphore(12)
        self.session = Session()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_forever()
        finally:
            pending = asyncio.all_tasks(self.loop)
            for task in pending:
                task.cancel()
            self.loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            self.session.disconnect()
            self.loop.close()

    def submit(self, device, args, notify):
        if not self.slots.acquire(False):
            notify("Queue full. Try again.")
            return
        deadline = time.monotonic() + 10

        async def send():
            try:
                await asyncio.wait_for(self.session.execute(device, args, deadline), 11)
            except StaleCommand as exc:
                notify(str(exc))
            except TimeoutError:
                notify("Timeout. Delivery unknown.")
            except Exception:  # noqa: BLE001 - isolate individual commands and redact input
                notify("Delivery unknown. Check Diagnostics.")
            else:
                notify("Sent · TV response unconfirmed")
            finally:
                self.slots.release()

        asyncio.run_coroutine_threadsafe(send(), self.loop)

    def close(self):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=2)
