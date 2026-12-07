#!/bin/sh
# Installa PortWatch per l'utente corrente, senza sudo, con la voce nel menu delle applicazioni.
#     ./install.sh            installa o aggiorna
#     ./install.sh --remove   disinstalla
set -eu
cd "$(dirname "$0")"

bin="$HOME/.local/bin/portwatch"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
desktop="$data/applications/portwatch.desktop"

case "${1:-}" in
"") ;;
--remove)
    rm -f "$bin" "$desktop" "$data"/icons/hicolor/*/apps/portwatch.png
    echo "PortWatch disinstallato."
    exit
    ;;
*)
    echo "Uso: $0 [--remove]" >&2
    exit 2
    ;;
esac

install -Dm755 portwatch "$bin"
for icon in icons/door-*.png; do
    size=${icon#icons/door-}
    size=${size%.png}
    install -Dm644 "$icon" "$data/icons/hicolor/${size}x$size/apps/portwatch.png"
done
# percorso completo: ~/.local/bin può mancare dal PATH della sessione grafica
install -Dm644 portwatch.desktop "$desktop"
sed -i "s|^Exec=portwatch|Exec=\"$bin\"|" "$desktop"
echo "PortWatch installato in $bin: lo trovi nel menu delle applicazioni."
