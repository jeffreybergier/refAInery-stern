#!/bin/sh
# Run from a reviewed checkout with a locally supplied, pinned VICI wheel.
set -eu
wheel=${1:?Supply the path to vici-6.0.3-py3-none-any.whl}
wheel=$(realpath -- "$wheel")
cd "$(dirname "$0")"
/usr/bin/python3 -I -c 'import sys; assert sys.version_info >= (3, 11)'
install -d -m 0755 /usr/local/lib/stern
stage=$(mktemp -d /usr/local/lib/stern/.stage.XXXXXXXX)
trap 'rm -rf "$stage"' EXIT
install -m 0644 -- "$wheel" "$stage/vici.whl"
(cd "$stage" && echo '734f52b57e329fbd58f3bffd1305d6546be174aeb35bc4a2ef45c257e95ad924  vici.whl' | sha256sum -c -)
/usr/bin/python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import vici' "$stage/vici.whl"
mv -f "$stage/vici.whl" /usr/local/lib/stern/vici.whl
install -m 0755 stern.py /usr/local/bin/sternctl
install -m 0644 systemd/stern-watch@.service /etc/systemd/system/stern-watch@.service
systemctl daemon-reload
printf '%s\n' 'Installed. No device configuration, enrollment, or service restart performed.'
