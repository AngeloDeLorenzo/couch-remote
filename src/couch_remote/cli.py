#!/usr/bin/env python3
import argparse
import asyncio
import fcntl
import functools
import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import termios
import threading
import time
import uuid
from pathlib import Path

from androidtvremote2 import (
    AndroidTVRemote,
    CannotConnect,
    ConnectionClosed,
    InvalidAuth,
)
from androidtvremote2.certificate_generator import generate_selfsigned_cert
from androidtvremote2.remotemessage_pb2 import RemoteKeyCode

from . import __version__ as VERSION

BASE = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "couch-remote"
DEVICES = BASE / "devices.json"
OLD_BASE = Path.home() / ".local/share/tv-remote"
LEGACY_DEVICES = OLD_BASE / "devices.json"
LEGACY_CERT = OLD_BASE / "client.pem"
LEGACY_KEY = OLD_BASE / "key.pem"
DEFAULT_NAME = "Living Room TV"
CLIENT_NAME = "Couch Remote"


ALIASES = {
    "ok": "DPAD_CENTER",
    "enter": "DPAD_CENTER",
    "su": "DPAD_UP",
    "giu": "DPAD_DOWN",
    "giù": "DPAD_DOWN",
    "sinistra": "DPAD_LEFT",
    "destra": "DPAD_RIGHT",
    "back": "BACK",
    "indietro": "BACK",
    "home": "HOME",
    "menu": "MENU",
    "exit": "ESCAPE",
    "esci": "ESCAPE",
    "input": "TV_INPUT",
    "source": "TV_INPUT",
    "sorgente": "TV_INPUT",
    "guide": "GUIDE",
    "guida": "GUIDE",
    "info": "INFO",
    "settings": "SETTINGS",
    "impostazioni": "SETTINGS",
    "search": "SEARCH",
    "cerca": "SEARCH",
    "lang": "LANGUAGE_SWITCH",
    "lingua": "LANGUAGE_SWITCH",
    "text": "TV_TELETEXT",
    "txt": "TV_TELETEXT",
    "teletext": "TV_TELETEXT",
    "captions": "CAPTIONS",
    "sottotitoli": "CAPTIONS",
    "power": "POWER",
    "off": "SLEEP",
    "tvpower": "TV_POWER",
    "tv": "TV",
    "mute": "VOLUME_MUTE",
    "vol+": "VOLUME_UP",
    "volup": "VOLUME_UP",
    "volume+": "VOLUME_UP",
    "vol-": "VOLUME_DOWN",
    "voldown": "VOLUME_DOWN",
    "volume-": "VOLUME_DOWN",
    "ch+": "CHANNEL_UP",
    "canale+": "CHANNEL_UP",
    "ch-": "CHANNEL_DOWN",
    "canale-": "CHANNEL_DOWN",
    "play": "MEDIA_PLAY",
    "pause": "MEDIA_PAUSE",
    "pausa": "MEDIA_PAUSE",
    "playpause": "MEDIA_PLAY_PAUSE",
    "stop": "MEDIA_STOP",
    "rew": "MEDIA_REWIND",
    "ff": "MEDIA_FAST_FORWARD",
    "prev": "MEDIA_PREVIOUS",
    "next": "MEDIA_NEXT",
    "rec": "MEDIA_RECORD",
    "red": "PROG_RED",
    "green": "PROG_GREEN",
    "yellow": "PROG_YELLOW",
    "blue": "PROG_BLUE",
    "rosso": "PROG_RED",
    "verde": "PROG_GREEN",
    "giallo": "PROG_YELLOW",
    "blu": "PROG_BLUE",
}

APP_LINKS = {
    "youtube": "https://www.youtube.com/tv",
    "netflix": "https://www.netflix.com/title",
    "prime": "https://app.primevideo.com",
    "disney": "https://www.disneyplus.com",
}

DEFAULT_ACTION_MAP = {
    "back": "BACK",
    "blue": "PROG_BLUE",
    "captions": "CAPTIONS",
    "channel_down": "CHANNEL_DOWN",
    "channel_up": "CHANNEL_UP",
    "down": "DPAD_DOWN",
    "exit": "ESCAPE",
    "fast_forward": "MEDIA_FAST_FORWARD",
    "green": "PROG_GREEN",
    "guide": "GUIDE",
    "home": "HOME",
    "info": "INFO",
    "input": "TV_INPUT",
    "language": "LANGUAGE_SWITCH",
    "left": "DPAD_LEFT",
    "menu": "MENU",
    "mute": "VOLUME_MUTE",
    "pause": "MEDIA_PAUSE",
    "play": "MEDIA_PLAY",
    "ok": "DPAD_CENTER",
    "play_pause": "MEDIA_PLAY_PAUSE",
    "power": "POWER",
    "record": "MEDIA_RECORD",
    "red": "PROG_RED",
    "rewind": "MEDIA_REWIND",
    "right": "DPAD_RIGHT",
    "search": "SEARCH",
    "settings": "SETTINGS",
    "stop": "MEDIA_STOP",
    "subtitle": "CAPTIONS",
    "teletext": "TV_TELETEXT",
    "tv": "TV",
    "up": "DPAD_UP",
    "volume_down": "VOLUME_DOWN",
    "volume_up": "VOLUME_UP",
    "yellow": "PROG_YELLOW",
}

ACTION_ALIASES = {
    "ch+": "channel_up",
    "ch-": "channel_down",
    "sub": "subtitle",
    "txt": "teletext",
    "vol+": "volume_up",
    "vol-": "volume_down",
}

KEY_TEST_CANDIDATES = [
    "VOLUME_MUTE",
    "CAPTIONS",
    "TV_MEDIA_CONTEXT_MENU",
    "TV_CONTENTS_MENU",
    "MEDIA_AUDIO_TRACK",
    "LANGUAGE_SWITCH",
    "TV_AUDIO_DESCRIPTION",
    "TV_DATA_SERVICE",
    "BUTTON_SELECT",
    "BUTTON_1",
    "BUTTON_2",
    "BUTTON_3",
    "BUTTON_4",
    "BUTTON_5",
    "BUTTON_6",
    "BUTTON_7",
    "BUTTON_8",
    "BUTTON_9",
    "BUTTON_10",
    "BUTTON_11",
    "BUTTON_12",
]


def slugify(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip()).strip("-")
    return slug or "tv"


def default_config() -> dict:
    return {"default": "", "devices": {}}


def normalize_device(device: dict) -> dict:
    device.setdefault("id", uuid.uuid4().hex)
    if not device.get("schema"):
        if device.get("actions", {}).get("mute") == "MUTE" and "mute" not in device.get("macros", {}):
            device["actions"]["mute"] = "VOLUME_MUTE"
        device["schema"] = 2
    device.setdefault("backend", "androidtv")
    device.setdefault("actions", {})
    device.setdefault("macros", {})
    for action, key in DEFAULT_ACTION_MAP.items():
        device["actions"].setdefault(action, key)
    relocate_snap_credentials(device)
    return device


def relocate_snap_credentials(device: dict) -> None:
    """Use credentials copied by snapd into the current revision's data folder."""
    snap_data = os.environ.get("SNAP_USER_DATA")
    if not snap_data:
        return
    current = Path(snap_data)
    config_path = Path(".config/couch-remote")
    if BASE != current / config_path:
        return
    relative_dir = config_path / "devices" / device.get("credential_dir", slugify(device.get("name", "tv")))
    replacements = {}
    for field, filename in (("cert", "client.pem"), ("key", "key.pem")):
        saved = Path(device.get(field, ""))
        try:
            relative = saved.relative_to(current.parent)
        except ValueError:
            return
        if not relative.parts or not relative.parts[0].isdigit():
            return
        if Path(*relative.parts[1:]) != relative_dir / filename:
            return
        target = current / relative_dir / filename
        if not target.is_file():
            return
        replacements[field] = str(target)
    device.update(replacements)


_mutex = threading.RLock()
_local = threading.local()


def private_directory(path):
    if path.parent == BASE / "devices":
        private_directory(path.parent)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Invalid profile directory")
    if path.stat().st_mode & 0o777 != 0o700:
        path.chmod(0o700)


def locked(fn):
    @functools.wraps(fn)
    def transaction(*args, **kwargs):
        with _mutex:
            if getattr(_local, "locked", False):
                return fn(*args, **kwargs)
            private_directory(BASE)
            with (BASE / ".lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                _local.locked = True
                try:
                    return fn(*args, **kwargs)
                finally:
                    _local.locked = False

    return transaction


def private_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def validate_config(config):
    if not isinstance(config, dict) or not isinstance(config.get("devices"), dict):
        raise TypeError("Invalid devices.json structure")
    devices = config["devices"]
    if devices and config.get("default") not in devices:
        raise ValueError("Invalid default TV in devices.json")
    ids = set()
    for name, d in devices.items():
        if not isinstance(d, dict) or not name or not isinstance(d.get("host"), str) or not d["host"]:
            raise ValueError("Incomplete TV profile")
        if d.setdefault("name", name) != name:
            raise ValueError("Inconsistent TV name")
        for field in ("cert", "key", "mac"):
            if not isinstance(d.get(field, ""), str):
                raise TypeError("Invalid profile field: " + field)
        if not isinstance(d.get("actions", {}), dict) or not isinstance(d.get("macros", {}), dict):
            raise TypeError("Invalid TV mappings")
        if not isinstance(d.get("backend", ""), str):
            raise TypeError("Invalid TV backend")
        if "peer_sha256" in d and not re.fullmatch("[a-f0-9]{64}", str(d["peer_sha256"])):
            raise ValueError("Invalid TV identity")
        if any(not isinstance(k, str) or not k for k in d.get("actions", {}).values()):
            raise ValueError("Invalid key")
        for seq in d.get("macros", {}).values():
            if not isinstance(seq, list) or not seq or not all(isinstance(k, str) and k for k in seq):
                raise ValueError("Invalid macro")
        for field in ("id", "credential_dir"):
            if field in d and (not isinstance(d[field], str) or not re.fullmatch("[a-f0-9]{32}", d[field])):
                raise ValueError("Invalid profile identifier")
        if "id" in d:
            if d["id"] in ids:
                raise ValueError("Duplicate TV identifier")
            ids.add(d["id"])


@locked
def load_config() -> dict:
    src = DEVICES if DEVICES.exists() else LEGACY_DEVICES
    if not src.is_file() and not src.exists():
        return default_config()
    try:
        raw = src.read_bytes()
        config = json.loads(raw)
        validate_config(config)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Cannot read {src.name}. Original preserved. Check devices.json.bak.") from exc
    seen = set()
    for d in config["devices"].values():
        normalize_device(d)
        paths = {d.get(f) for f in ("key", "cert")} - {None, ""}
        duplicate = bool(paths & seen)
        seen.update(paths)
        if src == LEGACY_DEVICES or duplicate:
            private_directory(BASE / "devices")
            target = BASE / "devices" / uuid.uuid4().hex
            target.mkdir(mode=0o700)
            d["credential_dir"] = target.name
            for field, filename, fallback in (("cert", "client.pem", LEGACY_CERT), ("key", "key.pem", LEGACY_KEY)):
                old = Path(d.get(field) or (fallback if src == LEGACY_DEVICES else ""))
                if old.is_file():
                    private_write(target / filename, old.read_bytes())
                d[field] = str(target / filename)
        for field in ("cert", "key"):
            p = Path(d.get(field, ""))
            if (
                p.parent.parent == BASE / "devices"
                and p.parent.name not in (".", "..")
                and not p.is_symlink()
                and not p.parent.is_symlink()
                and not (BASE / "devices").is_symlink()
                and p.is_file()
            ):
                private_directory(p.parent)
                if p.stat().st_mode & 0o077:
                    p.chmod(0o600)
    if src != DEVICES or config != json.loads(raw):
        save_config(config)
    elif DEVICES.stat().st_mode & 0o077:
        DEVICES.chmod(0o600)
    return config


@locked
def save_config(config: dict) -> None:
    validate_config(config)
    if DEVICES.is_file():
        previous = DEVICES.read_bytes()
        validate_config(json.loads(previous))
        private_write(BASE / "devices.json.bak", previous)
    private_write(DEVICES, (json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode())


def get_device(name: str | None = None) -> dict:
    config = load_config()
    wanted = name or config.get("default")
    devices = config.get("devices", {})
    if wanted not in devices:
        names = ", ".join(devices) or "none"
        raise ValueError(f"Device not found: {wanted}. Saved devices: {names}")
    return devices[wanted]


@locked
def saved_operation(snapshot, operation, *args):
    if get_device(snapshot["name"]) != snapshot:
        raise ValueError("TV profile changed. Select again.")
    return operation(snapshot["name"], *args)


@locked
def save_mac(name, mac):
    config = load_config()
    config["devices"][name]["mac"] = valid_mac(mac)
    save_config(config)


@locked
def purge_credentials(directory_id):
    if not re.fullmatch("[0-9a-f]{32}", directory_id):
        raise ValueError("Only generated credential directories can be purged")
    folder = BASE / "devices" / directory_id
    if folder.is_symlink() or folder.parent.is_symlink():
        raise ValueError("Unexpected symbolic link")
    for d in load_config()["devices"].values():
        if any(Path(d.get(k, "")).resolve().is_relative_to(folder.resolve()) for k in ("cert", "key")):
            raise ValueError("Credentials still referenced by a saved TV")
    for filename in ("client.pem", "key.pem"):
        (folder / filename).unlink(missing_ok=True)
    folder.rmdir()


@locked
def restore_backup():
    raw = (BASE / "devices.json.bak").read_bytes()
    validate_config(json.loads(raw))
    if DEVICES.exists():
        private_write(BASE / ("devices.json.before-" + uuid.uuid4().hex), DEVICES.read_bytes())
    private_write(DEVICES, raw)


@locked
def set_default(name: str) -> None:
    config = load_config()
    if name not in config.get("devices", {}):
        raise ValueError(f"Device not found: {name}")
    config["default"] = name
    save_config(config)


@locked
def remove_device(name: str) -> None:
    config = load_config()
    devices = config.get("devices", {})
    if name not in devices:
        raise ValueError(f"Device not found: {name}")
    del devices[name]
    if config.get("default") == name:
        config["default"] = next(iter(devices), "")
    save_config(config)


def valid_mac(mac):
    if not mac:
        return ""
    if not re.fullmatch(r"(?:[\da-fA-F]{2}([:-]))(?:[\da-fA-F]{2}\1){4}[\da-fA-F]{2}|[a-fA-F0-9]{12}", mac):
        raise ValueError("Invalid MAC address")
    compact = mac.replace("-", "").replace(":", "")
    if not re.fullmatch("[0-9a-fA-F]{12}", compact) or compact == "000000000000":
        raise ValueError("Invalid MAC address")
    return ":".join(compact[i : i + 2].lower() for i in range(0, 12, 2))


def new_profile(name, host, mac, cert=None, key=None):
    if not name.strip() or not host.strip() or any(ch.isspace() for ch in host) or not (name + host).isprintable():
        raise ValueError("Name and host required")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if (
            len(host) > 253
            or re.fullmatch(r"[0-9.]+", host)
            or not all(
                re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", part)
                for part in host.rstrip(".").split(".")
            )
        ):
            raise ValueError("Invalid TV address") from None
    uid = uuid.uuid4().hex
    directory = BASE / "devices" / uid
    return normalize_device(
        {
            "name": name,
            "host": host,
            "mac": valid_mac(mac),
            "id": uid,
            "credential_dir": uid,
            "cert": cert or str(directory / "client.pem"),
            "key": key or str(directory / "key.pem"),
        }
    )


@locked
def put_device(name: str, host: str, mac: str = "", cert: str | None = None, key: str | None = None) -> dict:
    config = load_config()
    if name in config["devices"]:
        raise ValueError("TV already saved. Choose a different name.")
    device = new_profile(name, host, mac, cert, key)
    if cert and key:
        device.pop("credential_dir")
    elif not cert and not key:
        private_directory(Path(device["cert"]).parent)
    config["devices"][name] = device
    config["default"] = name
    save_config(config)
    return device


def normalize_key(value: str) -> str:
    lower = value.lower()
    if value == "MUTE":
        return "MUTE"
    if lower in ALIASES:
        return ALIASES[lower]
    if value.isdigit():
        return value
    return value.upper()


def normalize_action(value: str) -> str:
    lower = value.lower()
    return ACTION_ALIASES.get(lower, lower.replace("-", "_"))


def normalize_mapping_token(value: str) -> str:
    if value == "MUTE":
        return value
    action = normalize_action(value)
    if action in DEFAULT_ACTION_MAP:
        return DEFAULT_ACTION_MAP[action]
    return normalize_key(value)


def resolve_action(device: dict, action: str) -> str | list[str]:
    action = normalize_action(action)
    if action in device.get("macros", {}):
        return device["macros"][action]
    if action in device.get("actions", {}):
        return device["actions"][action]
    if action in DEFAULT_ACTION_MAP:
        return DEFAULT_ACTION_MAP[action]
    return normalize_key(action)


@locked
def set_action_mapping(device_name: str | None, action: str, key_or_sequence: list[str]) -> None:
    config = load_config()
    name = device_name or config.get("default")
    device = config["devices"][name]
    action = normalize_action(action)
    validate_keys([normalize_mapping_token(key) for key in key_or_sequence])
    if len(key_or_sequence) > 1:
        device.setdefault("macros", {})[action] = [normalize_mapping_token(key) for key in key_or_sequence]
        device.setdefault("actions", {}).pop(action, None)
    else:
        device.setdefault("actions", {})[action] = normalize_mapping_token(key_or_sequence[0])
        device.setdefault("macros", {}).pop(action, None)
    save_config(config)


@locked
def reset_action_mapping(device_name: str | None, action: str | None = None) -> None:
    config = load_config()
    name = device_name or config.get("default")
    device = config["devices"][name]
    if action:
        normalized = normalize_action(action)
        if normalized in DEFAULT_ACTION_MAP:
            device["actions"][normalized] = DEFAULT_ACTION_MAP[normalized]
        elif normalized in device["actions"] or normalized in device["macros"]:
            device["actions"].pop(normalized, None)
        else:
            raise ValueError("Unknown mapping")
        device.setdefault("macros", {}).pop(normalized, None)
    else:
        device["actions"] = dict(DEFAULT_ACTION_MAP)
        device["macros"] = {}
    save_config(config)


def local_broadcasts(host):
    """Use only connected IPv4 networks containing this TV."""
    import ifaddr

    try:
        address = ipaddress.IPv4Address(host)
        adapters = ifaddr.get_adapters()
    except (OSError, ValueError):
        return set()
    broadcasts = set()
    for adapter in adapters:
        for ip in adapter.ips:
            if ip.is_IPv4 and 0 < ip.network_prefix < 31:
                network = ipaddress.IPv4Network((ip.ip, ip.network_prefix), strict=False)
                if address in network:
                    broadcasts.add(str(network.broadcast_address))
    return broadcasts


def wake(device: dict) -> None:
    mac = valid_mac(device.get("mac", "")).replace(":", "")
    if not mac:
        raise ValueError("Missing MAC address for Wake-on-LAN")
    packet = bytes.fromhex("ff" * 6 + mac * 16)
    host = device["host"]
    broadcasts = ["255.255.255.255", *sorted(local_broadcasts(host))]
    targets = [(address, port) for address in broadcasts for port in (9, 7)]
    try:
        targets.append((str(ipaddress.IPv4Address(host)), 9))
    except ValueError:
        pass
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sent = False
        for target in targets:
            try:
                sock.sendto(packet, target)
                sent = True
            except OSError:
                if not sent and target == targets[-1]:
                    raise


async def wait_for_power(device, timeout=60):
    """Wake a responsive TV only after two independent standby confirmations."""

    async def poll():
        standby_peer = None
        requested = False
        while True:
            remote = remote_for(device)
            try:
                await connect_remote(remote, timeout=8)
                await asyncio.sleep(0.8)
                require_connection(remote)
                if remote.is_on is True:
                    return True
                if remote.is_on is not False:
                    standby_peer = None
                elif not requested:
                    peer = peer_identity(remote._transport)
                    if standby_peer is None:
                        standby_peer = peer
                    elif standby_peer != peer:
                        raise ConnectionError("TV identity changed during wake")
                    else:
                        await asyncio.sleep(1.2)
                        require_connection(remote)
                        if remote.is_on is True:
                            return True
                        if remote.is_on is False:
                            if device.get("id") and get_device(device["name"]) != device:
                                raise ValueError("TV profile changed during wake")
                            requested = True
                            await dispatch(remote, device, ["key", "POWER"])
                            for _ in range(24):
                                await asyncio.sleep(0.25)
                                require_connection(remote)
                                if remote.is_on is True:
                                    return True
            except (CannotConnect, ConnectionClosed, TimeoutError):
                standby_peer = None
            finally:
                remote.disconnect()
            await asyncio.sleep(2)

    private_directory(BASE)
    with (BASE / ".wake.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("A wake check is already running") from None
        try:
            return await asyncio.wait_for(poll(), timeout)
        except TimeoutError:
            return False


def remote_for(device: dict) -> AndroidTVRemote:
    if not device.get("cert") or not device.get("key"):
        raise ValueError("Missing TV credentials. Check the profile before pairing.")
    remote = AndroidTVRemote(CLIENT_NAME, device["cert"], device["key"], device["host"], enable_ime=True)
    remote.expected_peer = device.get("peer_sha256")
    return remote


def peer_identity(transport):
    tls = transport.get_extra_info("ssl_object") if transport else None
    cert = tls.getpeercert(binary_form=True) if tls else None
    if not cert:
        raise ConnectionError("TV identity unavailable")
    return hashlib.sha256(cert).hexdigest()


async def connect_remote(remote: AndroidTVRemote, timeout: float = 8.0) -> None:
    try:
        # Retry only during connection setup. Keep the original overall deadline.
        async with asyncio.timeout(timeout):
            try:
                await remote.async_connect()
            except (CannotConnect, ConnectionClosed):
                remote.disconnect()
                await asyncio.sleep(0.35)
                await remote.async_connect()
        if remote.expected_peer and peer_identity(remote._transport) != remote.expected_peer:
            remote.disconnect()
            raise ConnectionError("TV certificate changed. Check the selected TV before pairing again.")
    except InvalidAuth as exc:
        if isinstance(exc.__cause__, FileNotFoundError):
            raise FileNotFoundError("Local credentials missing. Check profile or restore backup.") from exc
        reason = getattr(exc.__cause__, "reason", "")
        if reason == "SSLV3_ALERT_CERTIFICATE_UNKNOWN":
            raise ConnectionError("TV rejected the client certificate. Verify TV and pairing.") from exc
        raise ConnectionError("TLS connection failed. Check TV and credentials.") from exc
    except TimeoutError as exc:
        raise TimeoutError("Timed out while connecting to Android TV Remote service") from exc


async def ensure_cert(remote: AndroidTVRemote) -> None:
    cert, key = Path(remote._certfile), Path(remote._keyfile)
    if cert.is_file() and key.is_file():
        return
    if cert.exists() or key.exists():
        raise ValueError("Incomplete credentials. Preserve existing files and pair separately.")
    private_directory(cert.parent)
    public, private = await asyncio.to_thread(generate_selfsigned_cert, CLIENT_NAME)
    private_write(cert, public)
    private_write(key, private)


def validate_keys(keys):
    for raw in keys:
        key = normalize_key(raw)
        if key.isascii() and key.isdigit():
            continue
        RemoteKeyCode.Value("KEYCODE_" + key.removeprefix("KEYCODE_"))


def require_connection(remote):
    protocol = remote._remote_message_protocol
    if (
        not remote._transport
        or remote._transport.is_closing()
        or not protocol
        or protocol.transport is not remote._transport
    ):
        raise ConnectionError("TV connection closed. Command delivery unknown.")


def action_keys(device, actions):
    keys = []
    for action in actions:
        value = resolve_action(device, action)
        keys.extend(value if isinstance(value, list) else [value])
    return keys


async def dispatch(remote, device, args, check=lambda: None):
    check()
    require_connection(remote)
    if args[0] == "text":
        remote.send_text(args[1])
    elif args[0] == "launch":
        remote.send_launch_app_command(APP_LINKS.get(args[1].lower(), args[1]))
    else:
        keys = args[1:] if args[0] == "key" else action_keys(device, args)
        validate_keys(keys)
        first = True
        for item in keys:
            key = normalize_key(item)
            for part in key if key.isdigit() else [key]:
                if not first:
                    await asyncio.sleep(0.25)
                first = False
                check()
                require_connection(remote)
                remote.send_key_command(part)
    await asyncio.sleep(0)
    require_connection(remote)


async def send_once(device, args):
    remote = remote_for(device)
    try:
        await connect_remote(remote)
        await dispatch(remote, device, args)
    finally:
        remote.disconnect()


async def send_keys(device, keys):
    validate_keys(keys)
    await send_once(device, ["key", *keys])


async def send_actions(device, actions):
    await send_keys(device, action_keys(device, actions))


async def send_text(device, text):
    await send_once(device, ["text", text])


async def status(device: dict) -> None:
    remote = remote_for(device)
    try:
        await connect_remote(remote)
        await asyncio.sleep(0.5)
        require_connection(remote)
        print(f"{device['name']}: on={remote.is_on} app={remote.current_app or '-'} host={device['host']}")
        if remote.volume_info:
            volume = remote.volume_info
            print(f"volume={volume['level']}/{volume['max']} muted={volume['muted']}")
    finally:
        remote.disconnect()


def tcp_check(host: str, port: int, timeout: float = 1.5) -> tuple[bool, str]:
    start = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            elapsed = int((time.monotonic() - start) * 1000)
            return True, f"open ({elapsed} ms)"
    except OSError as exc:
        return False, str(exc)


async def diagnose(device: dict) -> bool:
    print(f"Device: {device['name']}")
    print(f"Backend: {device.get('backend', 'androidtv')}")
    print(f"Host: {device.get('host', '-')}")
    print(f"MAC: {device.get('mac') or '-'}")
    print("TV identity:", "pinned" if device.get("peer_sha256") else "unverified (pair to verify)")
    ports = {6466: "Android TV Remote", 8008: "Cast HTTP", 8009: "Cast TLS"}
    checks = await asyncio.gather(*(asyncio.to_thread(tcp_check, device["host"], p) for p in ports))
    for (port, name), (_, detail) in zip(ports.items(), checks):
        print(f"Port {port} ({name}): {detail}")
    if not all(Path(device.get(field, "")).is_file() for field in ("cert", "key")):
        print("Local credentials missing. Check profile or restore backup.")
        return False
    try:
        ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_cert_chain(
            device["cert"], device["key"], password=lambda: b""
        )
    except (OSError, ValueError):
        print("Invalid or unreadable local credentials.")
        return False
    print("Local certificate and key match.")
    remote = remote_for(device)
    try:
        await connect_remote(remote)
        await asyncio.sleep(0.5)
        require_connection(remote)
        print("Remote connection: ok")
        print(f"Power: {'on' if remote.is_on else 'off/unknown'}")
        print(f"Current app: {remote.current_app or '-'}")
        if remote.volume_info:
            volume = remote.volume_info
            print(f"Volume: {volume['level']}/{volume['max']} muted={volume['muted']}")
        if remote.device_info:
            print(f"Device info: {remote.device_info}")
    except Exception as exc:  # noqa: BLE001 - display protocol errors in diagnostics
        print(f"Remote connection: failed {exc}")
        return False
    else:
        return True
    finally:
        remote.disconnect()


async def launch(device: dict, app: str) -> None:
    await send_once(device, ["launch", app])


@locked
def commit_pair(profile, previous):
    config = load_config()
    name = profile["name"]
    current = config["devices"].get(name)
    if previous != current:
        raise ValueError("TV changed during pairing. Check your saved profiles.")
    config["devices"][name] = profile
    config["default"] = name
    save_config(config)


async def read_code():
    """Bound even partial pipe reads and restore terminal echo on cancellation."""
    fd = sys.stdin.fileno()
    if stat.S_ISREG(os.fstat(fd).st_mode):
        return sys.stdin.readline(64)
    loop = asyncio.get_running_loop()
    result = loop.create_future()
    buffer = bytearray()

    def readable():
        if result.done():
            return
        try:
            part = os.read(fd, 64)
        except OSError as exc:
            result.set_exception(exc)
            return
        buffer.extend(part)
        if not part or b"\n" in buffer or len(buffer) >= 64:
            result.set_result(bytes(buffer).partition(b"\n")[0].decode("ascii", "replace"))

    settings = termios.tcgetattr(fd) if os.isatty(fd) else None
    try:
        if settings:
            hidden = list(settings)
            hidden[3] &= ~termios.ECHO
            termios.tcsetattr(fd, termios.TCSANOW, hidden)
        try:
            loop.add_reader(fd, readable)
        except PermissionError:
            return sys.stdin.readline(64)
        try:
            return await asyncio.wait_for(result, 60)
        finally:
            loop.remove_reader(fd)
    finally:
        if settings:
            termios.tcsetattr(fd, termios.TCSAFLUSH, settings)
            print()


async def pair_device(
    name: str, host: str, code: str | None = None, mac: str = "", replace=False, prompt=None, expected=...
) -> None:
    previous = load_config()["devices"].get(name)
    if expected is not ... and expected != previous:
        raise ValueError("TV profile changed. Select again.")
    if previous and previous["host"] != host and not replace:
        raise ValueError("Name already used by another address. Use another name or confirm --replace.")
    candidate = new_profile(name, host, mac or (previous or {}).get("mac", ""))
    if previous and previous["host"] != host and not mac:
        candidate["mac"] = ""
    if previous:
        for field in ("actions", "macros", "id"):
            candidate[field] = previous[field]
    directory = Path(candidate["key"]).parent
    remote = remote_for(candidate)
    private_directory(directory.parent)
    directory.mkdir(mode=0o700)
    committed = False
    try:
        await ensure_cert(remote)
        await asyncio.wait_for(remote.async_start_pairing(), timeout=20)
        candidate["peer_sha256"] = peer_identity(remote._pairing_message_protocol.transport)
        if prompt:
            code = await asyncio.wait_for(prompt(), 60)
        if code is None:
            print("Code shown on the TV: ", end="", flush=True)
            code = await read_code()
        if not code.strip():
            raise ValueError("Pairing canceled")
        try:
            await asyncio.wait_for(remote.async_finish_pairing(code.strip().replace(" ", "")), timeout=20)
        except (InvalidAuth, ValueError):
            raise ValueError("TV rejected the pairing code") from None
        commit_pair(candidate, previous)
        committed = True
        if not prompt:
            print(f"Pairing complete: {name} ({host})")
    finally:
        remote.disconnect()
        if not committed:
            shutil.rmtree(directory, ignore_errors=True)


def _decode_service_name(name: str) -> str:
    label = name.split("._androidtvremote2._tcp.", 1)[0].rstrip(".")
    return label.replace("\\032", " ").replace("\\046", "&") or "Android TV"


def _scan_devices_zeroconf(timeout: float = 6.0) -> list[dict]:
    try:
        from zeroconf import ServiceBrowser, ServiceListener, Zeroconf
    except ImportError:
        return []

    service_type = "_androidtvremote2._tcp.local."
    devices: dict[tuple[str, str], dict] = {}

    class Listener(ServiceListener):
        def add_service(self, zc, type_, name) -> None:
            info = zc.get_service_info(type_, name, timeout=2000)
            if not info:
                return
            addresses = info.parsed_scoped_addresses() or info.parsed_addresses()
            if not addresses:
                return
            host = next((address for address in addresses if "." in address), addresses[0])
            device = {"name": _decode_service_name(name), "host": host, "mac": ""}
            for key, value in info.properties.items():
                text_key = key.decode("utf-8", "ignore") if isinstance(key, bytes) else str(key)
                text_value = value.decode("utf-8", "ignore") if isinstance(value, bytes) else str(value)
                if text_key == "bt":
                    device["bluetooth_mac"] = text_value.lower()
            devices[(device["name"], device["host"])] = device

        def update_service(self, zc, type_, name) -> None:
            self.add_service(zc, type_, name)

        def remove_service(self, zc, type_, name) -> None:
            return None

    zeroconf = Zeroconf()
    try:
        ServiceBrowser(zeroconf, service_type, listener=Listener())
        time.sleep(timeout)
    finally:
        zeroconf.close()
    return list(devices.values())


def _scan_devices_avahi() -> list[dict]:
    try:
        result = subprocess.run(
            ["avahi-browse", "-rt", "_androidtvremote2._tcp"],
            text=True,
            capture_output=True,
            timeout=8,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    devices: list[dict] = []
    current: dict | None = None
    for line in result.stdout.splitlines():
        line = line.strip()
        if line.startswith("="):
            left = line.split("_androidtvremote2._tcp", 1)[0]
            parts = left.split(maxsplit=3)
            name = parts[3].strip() if len(parts) == 4 else "Android TV"
            current = {"name": name or "Android TV", "host": "", "mac": ""}
            devices.append(current)
        elif current and line.startswith("address ="):
            current["host"] = line.split("[", 1)[1].split("]", 1)[0]
        elif current and line.startswith("txt ="):
            match = re.search(r"bt=([0-9A-Fa-f:]+)", line)
            if match:
                current["bluetooth_mac"] = match.group(1).lower()
    unique: dict[tuple[str, str], dict] = {}
    for device in devices:
        if device.get("host"):
            unique[(device["name"], device["host"])] = device
    return list(unique.values())


def _mac_for_host(host: str, timeout: float = 1.0) -> str:
    """Best-effort network MAC lookup via the system ARP table.

    mDNS discovery does not advertise the network MAC needed for Wake-on-LAN,
    so we contact the device to populate the ARP cache and then read it back.
    Works when the device is reachable on the local subnet (i.e. during a scan).
    """
    for port in (6466, 8009, 8008):
        try:
            with socket.create_connection((host, port), timeout=timeout):
                break
        except OSError:
            continue
    try:
        with open("/proc/net/arp", encoding="utf-8") as fh:
            next(fh, None)
            for line in fh:
                fields = line.split()
                if len(fields) >= 4 and fields[0] == host:
                    mac = fields[3].lower()
                    if re.fullmatch(r"[0-9a-f:]{17}", mac) and mac != "00:00:00:00:00:00":
                        return mac
    except OSError:
        pass
    return ""


def scan_devices() -> list[dict]:
    try:
        devices = _scan_devices_zeroconf()
    except Exception:  # noqa: BLE001 - independent Avahi fallback
        devices = []
    devices = devices or _scan_devices_avahi()
    for device in devices:
        if not device.get("mac") and device.get("host"):
            device["mac"] = _mac_for_host(device["host"])
    return devices


def list_devices() -> None:
    config = load_config()
    default = config.get("default")
    for name, device in config.get("devices", {}).items():
        mark = "*" if name == default else " "
        print(
            f"{mark} {name}\t{device.get('backend', 'androidtv')}\t{device.get('host', '-')}\t{device.get('mac', '-')}"
        )


def list_actions(device: dict) -> None:
    print(f"Actions for {device['name']} ({device.get('backend', 'androidtv')}):")
    actions = dict(DEFAULT_ACTION_MAP)
    actions.update(device.get("actions", {}))
    for name in sorted(set(actions) | set(device.get("macros", {}))):
        macro = device.get("macros", {}).get(name)
        value = " ".join(macro) if macro else actions[name]
        print(f"{name}\t{value}")


def list_key_candidates() -> None:
    for key in KEY_TEST_CANDIDATES:
        print(key)


def list_backends() -> None:
    print("androidtv\tAndroid TV / Google TV over Android TV Remote v2")


def profile_token(device):
    return hashlib.sha256(json.dumps(device, sort_keys=True).encode()).hexdigest()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="couch-remote",
        description="Remote control for Android TV and Google TV.",
        epilog='Examples: couch-remote scan | couch-remote pair --name "Living Room" --host 192.168.1.57 | couch-remote 5 | couch-remote --device "Living Room" vol+',
    )
    parser.add_argument("-d", "--device", help="Saved device name")
    parser.add_argument("--profile-id", help=argparse.SUPPRESS)
    parser.add_argument("--version", action="store_true", help="Show version and exit")
    parser.add_argument("args", nargs=argparse.REMAINDER)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    tokens = args.args
    try:
        if args.version:
            print(f"Couch Remote {VERSION}")
            return 0
        if not tokens:
            parser.print_help()
            return 2
        cmd = tokens[0].lower()
        if cmd == "version":
            print(f"Couch Remote {VERSION}")
            return 0
        if cmd == "purge-credentials":
            if len(tokens) != 3 or tokens[2] != "--confirm":
                raise ValueError("Usage: purge-credentials DIRECTORY_ID --confirm")
            purge_credentials(tokens[1])
            return 0
        if tokens == ["restore-backup", "--confirm"]:
            restore_backup()
            print("Backup restored. Previous file retained.")
            return 0
        if cmd == "scan":
            found = scan_devices()
            if tokens[1:] == ["--json"]:
                print(json.dumps(found))
                return 0
            if not found:
                print("No Android TV devices found.")
            for index, device in enumerate(found, 1):
                print(f"{index}. {device['name']}\t{device['host']}\t{device.get('mac', '')}")
            return 0
        if cmd in {"devices", "list"}:
            list_devices()
            return 0
        if cmd == "backends":
            list_backends()
            return 0
        if cmd == "actions":
            list_actions(get_device(args.device))
            return 0
        if cmd == "candidates":
            list_key_candidates()
            return 0
        if cmd == "map":
            if len(tokens) < 3:
                raise ValueError("Usage: couch-remote map ACTION KEY [KEY...]")
            set_action_mapping(args.device, tokens[1], tokens[2:])
            print(f"Mapped {tokens[1]} -> {' '.join(tokens[2:])}")
            return 0
        if cmd == "reset-map":
            action = tokens[1] if len(tokens) > 1 else None
            reset_action_mapping(args.device, action)
            print(f"Reset mapping: {action or 'all'}")
            return 0
        if cmd == "use":
            if len(tokens) < 2:
                raise ValueError("Usage: couch-remote use NAME")
            set_default(" ".join(tokens[1:]))
            print(f"Default device: {' '.join(tokens[1:])}")
            return 0
        if cmd in {"remove", "delete"}:
            if len(tokens) < 2:
                raise ValueError("Usage: couch-remote remove NAME")
            removed = get_device(" ".join(tokens[1:]))
            saved_operation(removed, remove_device)
            if removed.get("credential_dir"):
                print("Retained credentials:", removed["credential_dir"])
            print(f"Removed: {' '.join(tokens[1:])}")
            return 0
        if cmd == "add":
            if len(tokens) < 3:
                raise ValueError("Usage: couch-remote add NAME HOST [MAC]")
            mac = valid_mac(tokens[-1]) if len(tokens) >= 4 else ""
            host = tokens[2] if len(tokens) >= 4 else tokens[-1]
            if len(tokens) > 4:
                raise ValueError("Quote TV names containing spaces")
            name_tokens = tokens[1:2]
            name = " ".join(name_tokens)
            put_device(name, host, mac)
            print(f"Added: {name} ({host})")
            return 0
        if cmd == "pair":
            pair_parser = argparse.ArgumentParser(prog="tv pair")
            pair_parser.add_argument("--name", required=True)
            pair_parser.add_argument("--host", required=True)
            pair_parser.add_argument("--mac", default="")
            pair_parser.add_argument("--replace", action="store_true")
            pair_args = pair_parser.parse_args(tokens[1:])
            asyncio.run(pair_device(pair_args.name, pair_args.host, None, pair_args.mac, pair_args.replace))
            return 0
        device = get_device(args.device)
        if args.profile_id and args.profile_id != profile_token(device):
            raise ValueError("TV profile changed")
        if cmd == "wake":
            wake(device)
            print(f"Wake-on-LAN sent to {device['name']}.", flush=True)
            if tokens[1:] == ["--check"]:
                if not asyncio.run(wait_for_power(device)):
                    print("Power not confirmed. Check network standby and Wake-on-LAN settings.")
                    return 1
                print("TV confirmed on.")
            return 0
        if cmd == "status":
            asyncio.run(status(device))
            return 0
        if cmd in {"diagnose", "doctor"}:
            return 0 if asyncio.run(diagnose(device)) else 1
        if cmd == "launch":
            if len(tokens) < 2:
                raise ValueError("Missing app name.")
            asyncio.run(launch(device, tokens[1]))
            return 0
        if cmd == "text-stdin":
            asyncio.run(send_text(device, sys.stdin.read()))
            return 0
        if cmd == "text":
            raise ValueError("Use text-stdin to avoid exposing text in process arguments.")
        if cmd == "key":
            if len(tokens) < 2:
                raise ValueError("Usage: couch-remote key KEY [KEY...]")
            asyncio.run(send_keys(device, tokens[1:]))
            return 0
        if cmd == "action":
            if len(tokens) < 2:
                raise ValueError("Usage: couch-remote action ACTION [ACTION...]")
            asyncio.run(send_actions(device, tokens[1:]))
            return 0
        asyncio.run(send_actions(device, tokens))
        return 0
    except Exception as exc:  # noqa: BLE001 - CLI error boundary
        if tokens and (
            tokens[0] == "text-stdin"
            or (tokens[0] == "pair" and not isinstance(exc, (ConnectionError, ValueError)))
        ):
            print(f"Operation failed ({type(exc).__name__})", file=sys.stderr)
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
