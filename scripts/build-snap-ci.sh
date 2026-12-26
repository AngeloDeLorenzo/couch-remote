#!/usr/bin/env bash
# Use the same Core 24 builder for local and CI checks. The build runs only
# in a disposable container, without host mounts or store credentials.
set -euo pipefail
image=ghcr.io/canonical/snapcraft:9_core24@sha256:3f143d74aec422a8744ac17dd536437cb5f7713cf976dec91ac2e1cfa05b010e
builder="$(docker create -i --workdir /candidate --entrypoint bash \
  -e SNAPCRAFT_BUILD_INFO=1 "$image" -ec '
    tar xf -
    # The 9.3.0 image puts the desktop extension and Python packages outside
    # their default search paths. Keep them private to the builder tools.
    cp -a /usr/lib/python3.12/site-packages/extensions/. /usr/share/snapcraft/extensions/
    for tool in /usr/libexec/snapcraft/craftctl /usr/bin/snapcraft; do
      sed "2i import sys; sys.path.insert(0, \"/usr/lib/python3.12/site-packages\")" "$tool" > "/usr/local/bin/${tool##*/}"
      chmod +x "/usr/local/bin/${tool##*/}"
    done
    /usr/local/bin/snapcraft pack --destructive-mode --output candidate.snap
  ')"
trap 'docker rm -f "$builder" >/dev/null' EXIT
git archive HEAD src/couch_remote data snap pyproject.toml README.md LICENSE MANIFEST.in CHANGELOG.md RELEASE.md |
  docker start -ai "$builder"
docker cp "$builder:/candidate/candidate.snap" ./couch-remote.snap
