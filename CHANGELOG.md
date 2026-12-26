# Changelog

## 1.1.0 - 2026-12-26

- Keep text and PINs out of the GUI command line and logs. Use text-stdin and interactive pairing.
- Stage pairing until acceptance, pin newly paired TVs, protect keys and serialize profile changes.
- Reuse Remote v2 connections with bounded delivery, validate macros and fix audio mute and minus aliases.
- Improve startup, accessibility, scan results, Wake-on-LAN and diagnostic exit codes.
- Wake LAN and `wake --check` now verify power and can wake a responsive TV after two independent standby confirmations. Network standby must be supported by the TV.
- Update Python packages, build Flatpak from the checked-out source and verify packages before release.

## 1.0.9 - 2026-10-27

- Repair saved pairing-certificate paths after Snap revision changes, using the existing credentials copied by snapd without changing custom certificate paths.
- Rebuild the Snap with updated Ubuntu packages, including the libxml2 fixes for USN-8910-1.

## 1.0.8 - 2026-06-14

- Corrected the Prime Video launcher button styling to use a blue button with white text

## 1.0.7 - 2026-06-09

- Discovered devices now get their network MAC address filled in automatically (read from the system ARP table during the scan), so Wake-on-LAN works without typing it by hand
- Fixed the setup window discarding the MAC address found during a scan

## 1.0.6 - 2026-06-09

- Reworked the remote window into a balanced two-column layout so it no longer runs off the bottom of smaller screens (it now fits comfortably at 720p and 1080p)
- Restyled the status bar at the bottom as a recessed LCD-style display

## 1.0.5 - 2026-06-09

- Fixed the "Pair Selected" button in the setup window, which raised an internal error (an undefined reference) and never started pairing. The 1.0.4 command-parsing fix was not enough on its own because the graphical pairing path crashed before launching the pairing command.

## 1.0.4 - 2026-06-09

- Fixed pairing command parsing when subcommand options are passed after `pair`
- Added pairing timeouts so the setup UI reports unresponsive TVs instead of appearing stuck

## 1.0.3 - 2026-06-09

- Fixed Android TV discovery inside Flatpak by using Python mDNS discovery instead of relying on the host `avahi-browse` command
- Added pinned Flatpak wheels for `zeroconf` and `ifaddr`

## 1.0.2 - 2026-06-08

- Renamed Flatpak app ID to `io.github.angelodelorenzo.couch-remote` to match the GitHub repository
- Added aarch64 Python dependency wheels to the Flatpak manifest
- Removed unnecessary XDG config filesystem permission
- Added IPC sharing required for fallback X11

## 1.0.1 - 2026-06-08

- Updated Flatpak manifest to use pinned Python wheel sources with SHA256 hashes
- Removed network access from the Flatpak build sandbox
- Verified Flatpak build with `--disable-download`

## 1.0.0 - 2026-06-08

First stable Android TV and Google TV focused release.

- Added GTK remote interface inspired by physical TV remotes
- Added Android TV Remote v2 pairing
- Added local network discovery
- Added multiple saved TV profiles
- Added Wake-on-LAN support
- Added configurable action-to-key mappings
- Added key tester for model-specific buttons
- Added text input from the computer keyboard
- Added diagnostics for connection and pairing troubleshooting
- Added command line interface
- Added desktop launcher, AppStream metadata, icon, and Flatpak manifest
