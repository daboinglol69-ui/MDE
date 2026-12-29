#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$HOME/.local/share/material1-apps"
ICON_DIR="$HOME/.local/share/icons/material1"
FONT_DIR="$HOME/.local/share/fonts/material1"
DESKTOP_DIR="$HOME/.local/share/applications"
THEME_DIR="$HOME/.local/share/themes/Material1"
WALLPAPER_FILE="$HOME/.local/share/wallpapers/material1-wallpaper.svg"
SCHEME_FILE="$HOME/.config/material1-scheme.json"
SESSION_FILE="/usr/share/wayland-sessions/material-de.desktop"

if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -d "${XDG_RUNTIME_DIR}" ] && [ -w "${XDG_RUNTIME_DIR}" ]; then
  RUNTIME_DIR="${XDG_RUNTIME_DIR}/material1"
else
  RUNTIME_DIR="/tmp/material1-${USER:-$(id -un)}"
fi

REMOVE_CONFIGS=0
RESTORE_BACKUP=0
REMOVE_SESSION=1

for arg in "$@"; do
  case "$arg" in
    --remove-configs)
      REMOVE_CONFIGS=1
      ;;
    --restore-latest-backup)
      RESTORE_BACKUP=1
      ;;
    --keep-session)
      REMOVE_SESSION=0
      ;;
    -h|--help)
      cat << 'EOF'
Usage: ./uninstall.sh [OPTIONS]

Safely removes Material Design 1 Tablet DE (MDE 1.0) user files and daemons.

Options:
  --remove-configs         Remove ~/.config/{labwc,waybar,rofi,swaync} and scheme file
  --restore-latest-backup  Restore the newest ~/.config/material1-backup-* directory
  --keep-session           Do not remove /usr/share/wayland-sessions/material-de.desktop
  -h, --help               Show this help message
EOF
      exit 0
      ;;
    *)
      echo "[MDE ERROR] Unknown option: $arg" >&2
      exit 1
      ;;
  esac
done

log_info() { echo "[MDE] $*"; }
log_warn() { echo "[MDE WARN] $*" >&2; }

stop_daemon() {
  local name="$1"
  local script_name="${name}.py"
  local sock="${RUNTIME_DIR}/${name}.sock"
  local pidfile="${RUNTIME_DIR}/${name}.pid"

  if [ -S "$sock" ]; then
    python3 - "$sock" << 'PYEOF' >/dev/null 2>&1 || true
import socket, sys
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.settimeout(0.6)
try:
    s.connect(sys.argv[1])
    s.sendall(b"QUIT\n")
finally:
    s.close()
PYEOF
  fi

  local pid=""
  if [ -f "$pidfile" ]; then
    pid="$(tr -d '[:space:]' < "$pidfile" || true)"
  fi

  if [ -n "$pid" ] && [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" >/dev/null 2>&1; then
    local cmdline=""
    if [ -r "/proc/$pid/cmdline" ]; then
      cmdline="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
    else
      cmdline="$(ps -p "$pid" -o args= 2>/dev/null || true)"
    fi
    if [[ "$cmdline" == *"$script_name"* ]]; then
      for _ in 1 2 3 4 5; do
        ! kill -0 "$pid" >/dev/null 2>&1 && break
        sleep 0.1
      done
      if kill -0 "$pid" >/dev/null 2>&1; then
        kill -TERM "$pid" >/dev/null 2>&1 || true
        for _ in 1 2 3 4 5; do
          ! kill -0 "$pid" >/dev/null 2>&1 && break
          sleep 0.1
        done
      fi
      if kill -0 "$pid" >/dev/null 2>&1; then
        kill -KILL "$pid" >/dev/null 2>&1 || true
      fi
    fi
  fi

  rm -f "$pidfile" "$sock"
}

log_info "Stopping MDE daemons..."
stop_daemon "material1-launcher"
stop_daemon "material1-recents"

log_info "Removing MDE application files, icons, fonts, theme, wallpaper, and desktop entries..."
rm -rf "$APP_DIR" "$ICON_DIR" "$FONT_DIR" "$THEME_DIR" "$RUNTIME_DIR"
if command -v fc-cache >/dev/null 2>&1; then
  fc-cache -f "$HOME/.local/share/fonts" >/dev/null 2>&1 || true
fi
rm -f "$WALLPAPER_FILE" "$HOME/.local/share/wallpapers/material1-lock.png" "$SCHEME_FILE" "$HOME/.config/material1-postinstall.json" "$HOME/.config/material1-settings.json" "$HOME/.config/material1-autostart-disabled" "$HOME/.local/bin/mdegears" "$HOME/.local/bin/mdefetch" "$HOME/.config/xdg-desktop-portal/mde-portals.conf" "$HOME/.config/xdg-desktop-portal-wlr/MDE" "$HOME/.config/systemd/user/mde-session.target"
if [ -d "$HOME/.config/autostart" ]; then
  for _ov in "$HOME/.config/autostart/"*.desktop; do
    [ -f "$_ov" ] && grep -qx "X-MDE-Override=true" "$_ov" 2>/dev/null && rm -f "$_ov"
  done
fi
rm -f \
  "$DESKTOP_DIR/material1-discover.desktop" \
  "$DESKTOP_DIR/material1-dolphin.desktop" \
  "$DESKTOP_DIR/material1-konsole.desktop" \
  "$DESKTOP_DIR/material1-mdeconnect.desktop" \
  "$DESKTOP_DIR/material1-kdeconnect.desktop" \
  "$DESKTOP_DIR/material1-mdevim.desktop" \
  "$DESKTOP_DIR/material1-postinstall.desktop" \
  "$DESKTOP_DIR/material1-settings.desktop"

if [ "$REMOVE_CONFIGS" -eq 1 ]; then
  log_info "Removing MDE desktop configs (labwc, waybar, rofi, swaync)..."
  rm -rf "$HOME/.config/labwc" "$HOME/.config/waybar" "$HOME/.config/rofi" "$HOME/.config/swaync"
fi

if [ "$RESTORE_BACKUP" -eq 1 ]; then
  LATEST_BACKUP="$(find "$HOME/.config" -maxdepth 1 -type d -name 'material1-backup-*' 2>/dev/null | sort | tail -n 1 || true)"
  if [ -n "$LATEST_BACKUP" ] && [ -d "$LATEST_BACKUP" ]; then
    log_info "Restoring configs from $LATEST_BACKUP..."
    for dir in labwc waybar rofi swaync; do
      if [ -d "$LATEST_BACKUP/$dir" ]; then
        rm -rf "$HOME/.config/$dir"
        cp -a "$LATEST_BACKUP/$dir" "$HOME/.config/$dir"
      fi
    done
  else
    log_warn "No material1-backup-* directory found under $HOME/.config."
  fi
fi

if [ "$REMOVE_SESSION" -eq 1 ]; then
  for _sf in "$SESSION_FILE" "/usr/local/share/wayland-sessions/material-de.desktop"; do
    if [ -f "$_sf" ]; then
      if sudo rm -f "$_sf" >/dev/null 2>&1; then
        log_info "Removed Wayland session file: $_sf"
      else
        log_warn "Could not remove $_sf (sudo required)."
      fi
    fi
  done
fi

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$DESKTOP_DIR" >/dev/null 2>&1 || true
fi

log_info "MDE 1.0 uninstall complete. System packages installed via your package manager were left untouched."
