# Couch Remote

Couch Remote is a GTK remote control for Android TV and Google TV devices on the local network.

It provides a physical remote-style interface, network discovery, pairing, saved TV profiles, Wake-on-LAN, configurable key mappings, text input, diagnostics, app launching, and a command line interface.

![Couch Remote main window](docs/screenshots/main-window.png)

## Features

- Android TV / Google TV pairing over Android TV Remote v2
- Local network discovery over mDNS (zeroconf, with an Avahi fallback)
- Multiple saved TV profiles
- Wake-on-LAN support
- Configurable action-to-key mappings per TV
- Key tester for model-specific buttons
- Text input from the computer keyboard
- Connection diagnostics
- GTK desktop interface
- Command line interface

## Install

### Snap Store

[![Get it from the Snap Store](https://snapcraft.io/static/images/badges/en/snap-store-black.svg)](https://snapcraft.io/couch-remote)

```bash
sudo snap install couch-remote
```

The snap auto-updates. For automatic MAC detection (used by Wake-on-LAN) also
connect the optional interface once:

```bash
sudo snap connect couch-remote:network-observe
```

### Flatpak repository (auto-updating)

Install directly from the project's GPG-signed Flatpak repository:

```bash
flatpak install --user https://angelodelorenzo.github.io/couch-remote/couch-remote.flatpakref
flatpak run io.github.angelodelorenzo.couch-remote
```

This installs the app and registers the repository as its origin, so new
versions arrive with a normal update:

```bash
flatpak update
```

The app needs the `org.gnome.Platform` runtime, which Flatpak pulls from Flathub
on first install. The repository is built for x86_64.

### Flatpak bundle (single file)

Prefer a one-off, offline install? Download the latest `couch-remote-*.flatpak`
bundle from the
[Releases page](https://github.com/AngeloDeLorenzo/couch-remote/releases/latest),
then:

```bash
# One-time: add Flathub so the GNOME runtime can be downloaded
flatpak remote-add --if-not-exists flathub https://flathub.org/repo/flathub.flatpakref

# Install the downloaded bundle (adjust the filename to the version you got)
flatpak install --user couch-remote-VERSION.flatpak

flatpak run io.github.angelodelorenzo.couch-remote
```

A bundle does not auto-update; reinstall a newer one to upgrade.

To uninstall (either method):

```bash
flatpak uninstall --user io.github.angelodelorenzo.couch-remote
```

## Install For Development

```bash
python3 -m venv --system-site-packages .venv
. .venv/bin/activate
pip install -e .
```

The GTK interface also requires PyGObject and GTK 3 from the system packages.
Discovery uses the bundled `zeroconf` dependency; `avahi-browse` is only used as
an optional fallback when the Python mDNS scan finds nothing.

On Debian-based systems:

```bash
sudo apt install python3-gi gir1.2-gtk-3.0
# optional, only for the discovery fallback:
sudo apt install avahi-utils
```

## Usage

Start the graphical interface:

```bash
couch-remote-gui
```

The title identifies the version and package. Substitute the corresponding command for `couch-remote` in the examples below.

| Package | CLI version check | Profile directory |
| --- | --- | --- |
| Snap | `couch-remote.cli --version` | `~/snap/couch-remote/current/.config/couch-remote/` |
| Flatpak | `flatpak run --command=couch-remote io.github.angelodelorenzo.couch-remote --version` | `~/.var/app/io.github.angelodelorenzo.couch-remote/config/couch-remote/` |
| Python | `.venv/bin/python -m couch_remote --version` | `$XDG_CONFIG_HOME/couch-remote/` (default `~/.config/couch-remote/`) |

Each installation uses separate profiles. Use the same package for setup and control. Install PyGObject and GTK for your distribution's system Python before creating the virtual environment.

From **Settings**, scan for Android TV devices, select one, then start pairing. The TV will show a code that must be entered in Couch Remote.

Command line examples:

```bash
couch-remote scan
couch-remote pair --name "Living Room TV" --host 192.168.1.50
couch-remote devices
couch-remote use "Living Room TV"
couch-remote status
couch-remote diagnose
couch-remote action volume_up
couch-remote text-stdin < message.txt
couch-remote launch youtube
```

## Key Mapping

Couch Remote sends logical actions such as `volume_up`, `subtitle`, `teletext`, `guide`, and `ok`. Every action can be remapped per device:

```bash
couch-remote actions
couch-remote candidates
couch-remote map subtitle CAPTIONS
couch-remote map subtitle TV_MEDIA_CONTEXT_MENU
couch-remote map service_menu SETTINGS DPAD_DOWN DPAD_CENTER
couch-remote reset-map subtitle
```

**Settings → Test Keys** assigns a single key to any standard action. Use the CLI for custom macros. Check `actions` and remove an individual mapping with `reset-map NAME`. Use `power` to toggle and `off` for Android SLEEP where supported. The standard audio mute is VOLUME_MUTE. Older profiles stored the same MUTE value for the default and an explicit choice. To restore microphone mute use `map mute KEYCODE_MUTE`.

The remote queue accepts up to 12 requests and discards requests after 10 seconds or a profile change. Sent indicates local submission. Check the TV before repeating a toggle.

## Wake-on-LAN

Use `couch-remote wake --check` or **TV Setup → Wake LAN**. The app sends magic packets on UDP ports 7 and 9 and checks the paired Remote v2 service for up to 60 seconds. If the same TV confirms standby over two separate connections, the app checks again immediately before sending POWER once. An unknown state never triggers POWER. Avoid pressing the physical power button during this check. A timeout means the app could not confirm power. Plain `wake` only checks packet submission.

Check the network MAC for the active interface. Enable network standby or remote start in the TV settings if supported. Some TVs disable Wi-Fi or Ethernet in standby. If the physical remote wakes the TV but the network cannot, check the TV's power-saving options before repeating pairing. Android SLEEP may be ignored on some models. Use the Power button once if the TV is visibly on.

## Diagnostics

When a TV stops responding, run:

```bash
couch-remote diagnose
```

The diagnostics report checks the selected profile, certificate files, Android TV and Cast ports, and the Android TV Remote connection state. The same report is available from **Settings** and **Diagnostics** in the GTK app.

## Data And Privacy

Couch Remote sends control data to your TV and uses local discovery. It does not send telemetry. Keyboard input stays out of command arguments, status messages and application logs. The CLI reads text from standard input including whitespace and final newlines. The old positional text and pairing code options have been retired. Check shell history and backups separately. **TV Setup → Delete old keyboard log** removes a previous version's `tv-gui.log` only after confirmation.

Keep the entire profile directory private, including `devices.json`, its last valid backup and the key files. Close the app and copy the directory before recovery. Run `restore-backup --confirm` to restore `devices.json.bak`. This preserves the current JSON under a unique name. It cannot restore deleted keys.

Pairing stages fresh credentials and saves them after TV acceptance. A confirmed pairing records the TV certificate fingerprint. A changed certificate blocks commands. Verify the TV, address and any reset before pairing again. Existing unpinned profiles remain usable. Diagnostics identifies them. Use a trusted network and pair again to enable verification. If the IP changes, check the device first and use `pair --name "Room" --host NEW_ADDRESS --replace`. Give different TVs unique names.

`remove NAME` forgets the profile and retains its files. Adding the same name starts a separate profile. After checking backups and other profiles, `purge-credentials DIRECTORY_ID --confirm` permanently deletes the two managed credential files from an unused generated directory. The CLI reports the directory ID on removal. Legacy and custom paths require manual review. Remove the association on the TV separately.

## Packaging

A Flatpak manifest is provided in:

```text
packaging/flatpak/io.github.angelodelorenzo.couch-remote.yml
```

The app id is:

```text
io.github.angelodelorenzo.couch-remote
```

To build and install it locally:

```bash
flatpak install flathub org.gnome.Platform//50 org.gnome.Sdk//50 org.flatpak.Builder
flatpak run org.flatpak.Builder --force-clean --install --user builddir \
  packaging/flatpak/io.github.angelodelorenzo.couch-remote.yml
```

To produce the single-file `.flatpak` bundle attached to releases:

```bash
flatpak run org.flatpak.Builder --force-clean --repo=repo builddir \
  packaging/flatpak/io.github.angelodelorenzo.couch-remote.yml
flatpak build-bundle repo couch-remote.flatpak io.github.angelodelorenzo.couch-remote master
```

## Limitations

Couch Remote 1.0 supports Android TV and Google TV only. Other TV ecosystems such as LG webOS, Samsung, Roku, and HDMI-CEC are intentionally out of scope for this release.

Some Android TV models use manufacturer-specific behavior for buttons such as subtitles, teletext, language, and colored keys. Use the key tester to find and remap the working code for your model.
