"""Fail a release if its payload differs from the checked-out project."""

import argparse
import hashlib
import re
import subprocess
import tomllib
import xml.etree.ElementTree as ET
from importlib.metadata import distributions
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("prefix", type=Path, help="Extracted snap root or Flatpak files directory")
parser.add_argument("--tag")
parser.add_argument("--snap", action="store_true")
args = parser.parse_args()
project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
version = project["version"]
if args.tag and args.tag != "v" + version:
    raise SystemExit("Tag mismatch")
prefix = args.prefix
sites = list(prefix.glob("lib/python*/site-packages"))
if not sites:
    raise SystemExit("No site-packages")
site = sites[0]
installed = {d.name.lower().replace("_", "-"): d.version for d in distributions(path=[str(site)])}
for pin in [*project["dependencies"], "couch-remote==" + version]:
    name, expected = pin.split("==")
    if installed.get(name) != expected:
        raise SystemExit(f"Wrong or missing {pin}: {installed.get(name)}")
    print(pin)
for source in sorted((root / "src/couch_remote").glob("*.py")):
    data = (site / "couch_remote" / source.name).read_bytes()
    if data != source.read_bytes():
        raise SystemExit(f"Wrong source: {source.name}")
    print(hashlib.sha256(data).hexdigest(), source.name)
meta = next((prefix / ("usr" if args.snap else "") / "share/metainfo").glob("*couch-remote.metainfo.xml"))
if ET.parse(meta).find("releases/release").attrib["version"] != version:
    raise SystemExit("AppStream version mismatch")
if args.snap:
    for filename in ("meta/snap.yaml", "snap/manifest.yaml"):
        content = (prefix / filename).read_text()
        if not re.search(r"^version: " + re.escape(version) + r"$", content, re.MULTILINE):
            raise SystemExit("Snap version mismatch")
    tiff = re.search(r"^- libtiff6(?::amd64)?=(\S+)", content, re.MULTILINE)
    if not tiff:
        raise SystemExit("Check libtiff6 in stage manifest")
    subprocess.run(["dpkg", "--compare-versions", tiff[1], "ge", "4.5.1+git230720-4ubuntu2.7"], check=True)
    print("libtiff6", tiff[1])
print("Verified", version)
