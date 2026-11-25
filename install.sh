#!/usr/bin/env bash
# User-level install for Fedora (no root needed except for the dnf line below).
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/fxlinux"
BIN="$HOME/.local/bin"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

if [ "${1:-}" = "--deps" ]; then
    sudo dnf install -y python3-gobject libadwaita pipewire pipewire-utils pulseaudio-utils ladspa-swh-plugins
    exit 0
fi

missing=()
command -v pipewire >/dev/null || missing+=(pipewire)
command -v pactl    >/dev/null || missing+=(pulseaudio-utils)
python3 -c 'import gi; gi.require_version("Adw","1")' 2>/dev/null || missing+=(python3-gobject libadwaita)
if [ ${#missing[@]} -gt 0 ]; then
    echo "Missing: ${missing[*]}"
    echo "Run:  ./install.sh --deps   (or: sudo dnf install ${missing[*]})"
    exit 1
fi

mkdir -p "$DEST" "$BIN" "$APPS"
rm -rf "$DEST/fxlinux"
cp -r "$SRC/fxlinux" "$DEST/fxlinux"

cat > "$BIN/fxlinux" <<EOF
#!/usr/bin/env bash
cd "$DEST" && exec python3 -m fxlinux "\$@"
EOF
chmod +x "$BIN/fxlinux"

sed "s|@EXEC@|$BIN/fxlinux|" "$SRC/fxlinux.desktop" > "$APPS/fxlinux.desktop"
update-desktop-database "$APPS" 2>/dev/null || true

echo "Installed. Launch 'FxLinux' from the app grid, or run: fxlinux"
echo "Make sure $BIN is on your PATH."
echo "Autostart with saved settings: add 'fxlinux --apply' to Startup Applications."
