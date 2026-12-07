#!/bin/sh
# Eseguibile Linux e archivio da distribuire, in dist/portwatch-linux-<architettura>.tar.gz:
#     sh packaging/linux/build.sh
# Servono uv e binutils. Da WSL usare una copia del repository dentro Linux: in /mnt/c uv
# sostituirebbe il .venv di Windows.
set -eu
cd "$(dirname "$0")/../.."

uv run pyinstaller packaging/portwatch.spec --noconfirm

name="portwatch-linux-$(uname -m)"
out="dist/$name"
rm -rf "$out"
install -Dm755 -t "$out" dist/portwatch packaging/linux/install.sh
install -Dm644 -t "$out" packaging/linux/portwatch.desktop LICENSE THIRD_PARTY_LICENSES
install -Dm644 -t "$out/icons" assets/icons/door-*.png
tar -C dist --owner=0 --group=0 -czf "$out.tar.gz" "$name"
rm -r "$out"
echo "Creato $out.tar.gz"
