# Release Checklist

## 1.1.0 release checks

1. Use a clean checkout. Run `xvfb-run -a python -m unittest discover -s tests` with GTK available, then validate desktop and AppStream files and run `python -m build`.
2. Run Build snap on main. Keep its run ID and SHA-256. Inspect the extracted snap/manifest.yaml against current noble-security. Check the CLI and GUI under confinement. Publish that build to edge, record its revision and test the refresh from stable. Promote the same run and revision using Publish snap. A different edge payload requires another review.
3. Build the Flatpak from the same commit using the README. Run `python3 scripts/verify-package.py builddir/files --tag v1.1.0`. Test with a disposable user and the previous 1.0.8 data format. Check the signed repository commit and bundle contents. A version tag triggers production deployment. Create only after review.
4. On two physical models, check first connection and repeated input, rejection and cancellation of pairing, TV reboot and IP changes, diagnostics, standby/wake, audio mute and restore, app launch and keyboard input. Use test text only. Record model, package, revision and timings. Check the public listings and update the external catalog to point to https://snapcraft.io/couch-remote if editable.

## 1.0.0

- [x] Remove machine-specific paths from application code
- [x] Use an empty first-run configuration
- [x] Store pairing certificates under `~/.config/couch-remote`
- [x] Add Android TV diagnostics
- [x] Add configurable key mappings
- [x] Add desktop launcher
- [x] Add AppStream metadata
- [x] Add scalable app icon
- [x] Add Flatpak manifest
- [x] Add changelog
- [x] Add basic automated tests
- [x] Validate Python syntax
- [x] Validate desktop metadata when tools are available
- [x] Build Python wheel and source distribution
- [x] Install Python wheel in a clean virtual environment
- [x] Build Flatpak locally
- [x] Install Flatpak locally
- [x] Run Flatpak CLI smoke test
- [x] Capture public screenshot with a generic TV name
- [ ] Test pairing on at least two additional Android TV or Google TV devices
- [x] Regenerate Flatpak manifest with pinned/offline Python dependency sources
- [x] Create Git tag `v1.0.0`
- [x] Push `main` and `v1.0.0` to GitHub
- [x] Create GitHub release with wheel and source distribution

## Known Limitations

- Only Android TV and Google TV devices are supported.
- Some TV models expose manufacturer-specific key behavior. Use **Settings** and **Test Keys** to remap actions when needed.
- Wake-on-LAN depends on the TV keeping its network interface awake in standby.
- The current Flatpak manifest uses pinned Python wheels for x86_64 and aarch64 builds.
