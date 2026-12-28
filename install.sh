#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$HOME/.local/share/material1-apps"
ICON_DIR="$HOME/.local/share/icons/material1"
DESKTOP_DIR="$HOME/.local/share/applications"

if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -d "${XDG_RUNTIME_DIR}" ] && [ -w "${XDG_RUNTIME_DIR}" ]; then
  RUNTIME_DIR="${XDG_RUNTIME_DIR}/material1"
else
  RUNTIME_DIR="/tmp/material1-${USER:-$(id -un)}"
fi

log_info() { echo "[MDE] $*"; }
log_warn() { echo "[MDE WARN] $*" >&2; }
log_err()  { echo "[MDE ERROR] $*" >&2; }

# --- Options ---
INSTALL_OPTIONAL=1
INSTALL_KDECONNECT=1
DETECT_ONLY=0

for arg in "$@"; do
  case "$arg" in
    --detect-only)
      DETECT_ONLY=1
      ;;
    --with-optional)
      INSTALL_OPTIONAL=1
      INSTALL_KDECONNECT=1
      ;;
    --without-optional|--minimal)
      INSTALL_OPTIONAL=0
      INSTALL_KDECONNECT=0
      ;;
    --with-kdeconnect)
      INSTALL_KDECONNECT=1
      ;;
    --no-kdeconnect)
      INSTALL_KDECONNECT=0
      ;;
    -h|--help)
      cat << 'EOF'
Usage: ./install.sh [OPTIONS]

Installs Material Design 1 Tablet DE (MDE 1.0) with required packages and
optional extras (including kdeconnectd for MDE Connect).

Options:
  --with-optional       Install required + all optional packages (default)
  --without-optional    Install required packages only (--minimal alias)
  --with-kdeconnect     Include kdeconnect/kdeconnectd even with --minimal
  --no-kdeconnect       Skip kdeconnect/kdeconnectd
  --detect-only         Print detected distro family and exit
  -h, --help            Show this help message
EOF
      exit 0
      ;;
    *)
      log_err "Unknown option: $arg (try --help)"
      exit 1
      ;;
  esac
done

# Helper: honor INSTALL_OPTIONAL and INSTALL_KDECONNECT for any distro's opt list
should_install_opt_pkg() {
  local pkg="$1"
  local lower
  lower="$(printf '%s' "$pkg" | tr '[:upper:]' '[:lower:]')"
  if [[ "$lower" == *kdeconnect* || "$lower" == *kde-connect* ]]; then
    [ "$INSTALL_KDECONNECT" -eq 1 ]
    return
  fi
  [ "$INSTALL_OPTIONAL" -eq 1 ]
}

# --- Distro Detection ---
detect_distro_family() {
  local os_release="${MDE_OS_RELEASE:-/etc/os-release}"
  local id=""
  local id_like=""

  if [ -r "$os_release" ]; then
    id="$(awk -F= '/^ID=/{gsub(/"/, "", $2); print tolower($2); exit}' "$os_release")"
    id_like="$(awk -F= '/^ID_LIKE=/{gsub(/"/, "", $2); print tolower($2); exit}' "$os_release")"
  fi

  case " $id $id_like " in
    *" nixos "*)
      echo "nixos"
      ;;
    *" fedora "*|*" nobara "*|*" ultramarine "*|*" bazzite "*|*" rhel "*|*" rocky "*|*" almalinux "*|*" centos "*)
      echo "fedora"
      ;;
    *" linuxmint "*|*" lmde "*)
      echo "mint"
      ;;
    *" ubuntu "*|*" pop "*|*" elementary "*|*" zorin "*)
      echo "ubuntu"
      ;;
    *" debian "*|*" kali "*|*" devuan "*|*" mx "*|*" raspbian "*)
      echo "debian"
      ;;
    *" arch "*|*" endeavouros "*|*" manjaro "*|*" cachyos "*|*" garuda "*|*" arcolinux "*|*" artix "*|*" steamos "*)
      echo "arch"
      ;;
    *" opensuse "*|*" opensuse-tumbleweed "*|*" opensuse-leap "*|*" opensuse-microos "*|*" opensuse-slowroll "*|*" suse "*)
      echo "opensuse"
      ;;
    *" alpine "*|*" postmarketos "*)
      echo "alpine"
      ;;
    *" solus "*)
      echo "solus"
      ;;
    *" gentoo "*)
      echo "gentoo"
      ;;
    *" freebsd "*)
      echo "freebsd"
      ;;
    *" void "*)
      echo "void"
      ;;
    *" lfs "*)
      echo "lfs"
      ;;
    *)
      if command -v dnf >/dev/null 2>&1; then
        echo "fedora"
      elif command -v apt-get >/dev/null 2>&1; then
        echo "debian"
      elif command -v pacman >/dev/null 2>&1; then
        echo "arch"
      elif command -v zypper >/dev/null 2>&1; then
        echo "opensuse"
      elif command -v apk >/dev/null 2>&1; then
        echo "alpine"
      elif command -v eopkg >/dev/null 2>&1; then
        echo "solus"
      elif command -v xbps-install >/dev/null 2>&1; then
        echo "void"
      elif command -v emerge >/dev/null 2>&1; then
        echo "gentoo"
      elif [ "$(uname -s 2>/dev/null || true)" = "FreeBSD" ] || command -v pkg >/dev/null 2>&1; then
        echo "freebsd"
      else
        echo "unknown"
      fi
      ;;
  esac
}

if [ "$DETECT_ONLY" -eq 1 ]; then
  detect_distro_family
  exit 0
fi

mkdir -p "$RUNTIME_DIR"
chmod 700 "$RUNTIME_DIR"

# --- Per-Distro Package Installers ---
install_fedora() {
  if ! command -v dnf >/dev/null 2>&1; then
    log_warn "Detected Fedora family, but dnf was not found. Skipping package install."
    return 0
  fi

  local req=(
    labwc waybar swaybg SwayNotificationCenter rofi-wayland swaylock
    papirus-icon-theme google-roboto-fonts librsvg2 python3-gobject gtk3 vim-enhanced wlrctl grim
  )
  local opt=(
    vte291 brightnessctl slurp wl-clipboard wtype wlr-randr NetworkManager bluez
    pulseaudio-utils power-profiles-daemon kde-connect polkit-gnome materia-gtk-theme
  )

  if pgrep -x dnf >/dev/null 2>&1 || pgrep -x dnf5 >/dev/null 2>&1; then
    log_warn "Another dnf process is currently running; wait for it to finish (or stop it) before continuing."
  fi

  local missing_req=()
  for pkg in "${req[@]}"; do
    if ! rpm -q "$pkg" >/dev/null 2>&1; then
      missing_req+=("$pkg")
    fi
  done

  if [ "${#missing_req[@]}" -gt 0 ]; then
    log_info "Fedora/DNF: installing missing required packages: ${missing_req[*]}"
    if ! sudo dnf install -y "${missing_req[@]}"; then
      log_warn "Standard dnf install failed; retrying with --skip-unavailable..."
      sudo dnf install -y --skip-unavailable "${missing_req[@]}" || {
        log_err "Failed to install required Fedora packages: ${missing_req[*]}"
        exit 1
      }
    fi
  else
    log_info "Fedora/DNF: all required packages are already installed."
  fi

  local missing_opt=()
  for pkg in "${opt[@]}"; do
    should_install_opt_pkg "$pkg" || continue
    if ! rpm -q "$pkg" >/dev/null 2>&1; then
      missing_opt+=("$pkg")
    fi
  done

  if [ "${#missing_opt[@]}" -gt 0 ]; then
    log_info "Fedora/DNF: installing missing optional packages in a single transaction: ${missing_opt[*]}"
    if ! sudo dnf install -y --skip-unavailable "${missing_opt[@]}"; then
      log_warn "Retrying optional packages with --skip-broken (DNF 4 compatibility)..."
      sudo dnf install -y --skip-broken "${missing_opt[@]}" || log_warn "Some optional Fedora packages were skipped or unavailable."
    fi
  else
    log_info "Fedora/DNF: all optional packages are already installed."
  fi
}

install_debian_family() {
  local label="$1"
  if ! command -v apt-get >/dev/null 2>&1; then
    log_warn "Detected $label, but apt-get was not found. Skipping package install."
    return 0
  fi

  local req=(
    labwc waybar swaybg sway-notification-center rofi swaylock
    papirus-icon-theme fonts-roboto librsvg2-common python3-gi gir1.2-gtk-3.0 vim wlrctl grim
  )
  local opt=(
    rofi-wayland gir1.2-vte-2.91 brightnessctl slurp wl-clipboard wtype wlr-randr
    network-manager bluez pulseaudio-utils power-profiles-daemon kdeconnect
    policykit-1-gnome materia-gtk-theme
  )

  log_info "$label/APT: refreshing package index..."
  sudo apt-get update -qq || log_warn "apt-get update reported warnings; continuing with cached index."

  local to_install=()
  local missing_unavail=()
  for pkg in "${req[@]}"; do
    if ! dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null | grep -q "install ok installed"; then
      if apt-cache show "$pkg" >/dev/null 2>&1; then
        to_install+=("$pkg")
      else
        missing_unavail+=("$pkg")
      fi
    fi
  done

  if [ "${#to_install[@]}" -gt 0 ]; then
    log_info "$label/APT: installing required packages: ${to_install[*]}"
    sudo apt-get install -y "${to_install[@]}" || {
      log_err "$label/APT: failed to install required packages: ${to_install[*]}"
      exit 1
    }
  fi

  if [ "${#missing_unavail[@]}" -gt 0 ]; then
    log_warn "$label/APT: these packages are not in your enabled repos: ${missing_unavail[*]}"
    if [ "$label" = "Linux Mint" ] || [ "$label" = "Ubuntu" ]; then
      log_warn "Older Ubuntu 24.04 / Mint 22 bases may lack 'labwc' or use 'rofi-wayland' instead of 'rofi'."
    fi
  fi

  for pkg in "${opt[@]}"; do
    should_install_opt_pkg "$pkg" || continue
    if ! dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null | grep -q "install ok installed"; then
      if apt-cache show "$pkg" >/dev/null 2>&1; then
        log_info "$label/APT: installing optional package: $pkg"
        sudo apt-get install -y "$pkg" >/dev/null 2>&1 || log_warn "Optional package '$pkg' failed to install."
      fi
    fi
  done
}

install_arch() {
  if ! command -v pacman >/dev/null 2>&1; then
    log_warn "Detected Arch family, but pacman was not found. Skipping package install."
    return 0
  fi

  local req=(
    labwc waybar swaybg swaync rofi swaylock
    papirus-icon-theme ttf-roboto librsvg python-gobject gtk3 vim
  )
  local opt=(
    vte3 brightnessctl grim wlr-randr networkmanager bluez
    libpulse power-profiles-daemon kdeconnect polkit-gnome
  )

  local to_install=()
  for pkg in "${req[@]}"; do
    if ! pacman -Qi "$pkg" >/dev/null 2>&1; then
      if pacman -Si "$pkg" >/dev/null 2>&1; then
        to_install+=("$pkg")
      else
        log_warn "Arch/pacman: required package '$pkg' not found in synced repos."
      fi
    fi
  done

  if [ "${#to_install[@]}" -gt 0 ]; then
    log_info "Arch/pacman: installing required packages: ${to_install[*]}"
    sudo pacman -S --needed --noconfirm "${to_install[@]}" || {
      log_err "Arch/pacman: failed to install required packages: ${to_install[*]}"
      exit 1
    }
  else
    log_info "Arch/pacman: all required packages are already installed."
  fi

  local opt_install=()
  for pkg in "${opt[@]}"; do
    should_install_opt_pkg "$pkg" || continue
    if ! pacman -Qi "$pkg" >/dev/null 2>&1 && pacman -Si "$pkg" >/dev/null 2>&1; then
      opt_install+=("$pkg")
    fi
  done
  if [ "${#opt_install[@]}" -gt 0 ]; then
    log_info "Arch/pacman: installing optional packages: ${opt_install[*]}"
    sudo pacman -S --needed --noconfirm "${opt_install[@]}" >/dev/null 2>&1 || log_warn "Some optional packages failed to install."
  fi

  if ! command -v wlrctl >/dev/null 2>&1; then
    log_info "Arch note: 'wlrctl' is in the AUR (optional, used by Recent Apps). Install with: yay -S wlrctl"
  fi
}

install_opensuse() {
  if ! command -v zypper >/dev/null 2>&1; then
    log_warn "Detected openSUSE, but zypper was not found. Skipping package install."
    return 0
  fi

  local req=(
    labwc waybar swaybg SwayNotificationCenter rofi-wayland swaylock
    papirus-icon-theme google-roboto-fonts librsvg-2-2 python3-gobject-Gdk gtk3-tools vim wlrctl grim
  )
  local opt=(
    typelib-1_0-Vte-2_91 brightnessctl slurp wl-clipboard wtype wlr-randr
    NetworkManager bluez pulseaudio-utils power-profiles-daemon kdeconnect-kde
    polkit-gnome
  )

  local to_install=()
  for pkg in "${req[@]}"; do
    if ! rpm -q "$pkg" >/dev/null 2>&1; then
      to_install+=("$pkg")
    fi
  done
  if [ "${#to_install[@]}" -gt 0 ]; then
    log_info "openSUSE/zypper: installing required packages: ${to_install[*]}"
    sudo zypper --non-interactive install "${to_install[@]}" || {
      log_warn "Some required openSUSE packages failed; check enabled repos."
    }
  else
    log_info "openSUSE/zypper: all required packages are already installed."
  fi

  local opt_install=()
  for pkg in "${opt[@]}"; do
    should_install_opt_pkg "$pkg" || continue
    if ! rpm -q "$pkg" >/dev/null 2>&1; then
      opt_install+=("$pkg")
    fi
  done
  if [ "${#opt_install[@]}" -gt 0 ]; then
    log_info "openSUSE/zypper: installing optional packages: ${opt_install[*]}"
    sudo zypper --non-interactive install --ignore-unknown "${opt_install[@]}" >/dev/null 2>&1 || log_warn "Some optional openSUSE packages were unavailable or skipped."
  fi
}

install_alpine() {
  if ! command -v apk >/dev/null 2>&1; then
    log_warn "Detected Alpine/postmarketOS, but apk was not found. Skipping package install."
    return 0
  fi

  local req=(
    labwc waybar swaybg swaync rofi-wayland swaylock
    papirus-icon-theme font-roboto librsvg py3-gobject3 gtk+3.0 vim grim
  )
  local opt=(
    vte3 brightnessctl wlrctl slurp wl-clipboard wlr-randr
    networkmanager bluez pulseaudio-utils power-profiles-daemon kdeconnect polkit-gnome
  )

  local to_install=("${req[@]}")
  for pkg in "${opt[@]}"; do
    should_install_opt_pkg "$pkg" || continue
    to_install+=("$pkg")
  done

  log_info "Alpine/apk: installing MDE packages (${#to_install[@]} selected)..."
  sudo apk add --no-cache "${to_install[@]}" || log_warn "Some Alpine packages were unavailable; check community/edge repositories."
}

install_solus() {
  if ! command -v eopkg >/dev/null 2>&1; then
    log_warn "Detected Solus, but eopkg was not found. Skipping package install."
    return 0
  fi

  local req=(
    labwc waybar swaybg swaync rofi swaylock
    papirus-icon-theme font-roboto-ttf librsvg python-gobject libgtk-3 vim grim
  )
  local opt=(
    vte brightnessctl slurp wl-clipboard wlr-randr
    network-manager bluez pulseaudio kdeconnect polkit-gnome
  )

  local to_install=("${req[@]}")
  for pkg in "${opt[@]}"; do
    should_install_opt_pkg "$pkg" || continue
    to_install+=("$pkg")
  done

  log_info "Solus/eopkg: installing MDE packages (${#to_install[@]} selected)..."
  sudo eopkg install -y "${to_install[@]}" || log_warn "Some Solus packages were unavailable or skipped."
}

install_gentoo() {
  if ! command -v emerge >/dev/null 2>&1; then
    log_warn "Detected Gentoo, but emerge was not found. Skipping package install."
    return 0
  fi

  local req=(
    gui-wm/labwc
    gui-apps/waybar
    gui-apps/swaybg
    gui-apps/swaylock
    gui-apps/rofi-wayland
    x11-themes/papirus-icon-theme
    media-fonts/roboto
    gnome-base/librsvg
    dev-python/pygobject
    x11-libs/gtk+:3
    app-editors/vim
    gui-apps/grim
  )
  local opt=(
    gui-apps/wlr-randr
    net-misc/networkmanager
    net-wireless/bluez
    kde-misc/kdeconnect
  )

  local pkgs=("${req[@]}")
  for pkg in "${opt[@]}"; do
    should_install_opt_pkg "$pkg" || continue
    pkgs+=("$pkg")
  done

  log_info "Gentoo/Portage: installing MDE dependencies via emerge (--noreplace)..."
  log_info "Note: gui-apps/swaync and gui-apps/wlrctl may require the GURU overlay."
  sudo emerge --ask=n --noreplace "${pkgs[@]}" || log_warn "emerge reported errors; check USE flags or GURU overlay."
}

install_void() {
  if ! command -v xbps-install >/dev/null 2>&1; then
    log_warn "Detected Void Linux, but xbps-install was not found. Skipping package install."
    return 0
  fi

  local req=(
    labwc Waybar swaybg SwayNotificationCenter rofi swaylock
    papirus-icon-theme google-roboto-fonts librsvg python3-gobject gtk+3 vim
  )
  local opt=(
    vte3 brightnessctl grim wlr-randr NetworkManager bluez
    pulseaudio-utils power-profiles-daemon kdeconnect polkit-gnome wlrctl
  )

  local to_install=()
  for pkg in "${req[@]}"; do
    if ! xbps-query "$pkg" >/dev/null 2>&1; then
      if xbps-query -R "$pkg" >/dev/null 2>&1; then
        to_install+=("$pkg")
      else
        log_warn "Void/XBPS: required package '$pkg' not found in repo index."
      fi
    fi
  done

  if [ "${#to_install[@]}" -gt 0 ]; then
    log_info "Void/XBPS: installing required packages: ${to_install[*]}"
    sudo xbps-install -Sy "${to_install[@]}" || {
      log_err "Void/XBPS: failed to install required packages: ${to_install[*]}"
      exit 1
    }
  else
    log_info "Void/XBPS: all required packages are already installed."
  fi

  for pkg in "${opt[@]}"; do
    should_install_opt_pkg "$pkg" || continue
    if ! xbps-query "$pkg" >/dev/null 2>&1 && xbps-query -R "$pkg" >/dev/null 2>&1; then
      sudo xbps-install -Sy "$pkg" >/dev/null 2>&1 || log_warn "Optional package '$pkg' failed to install."
    fi
  done
}

install_freebsd() {
  if ! command -v pkg >/dev/null 2>&1; then
    log_warn "Detected FreeBSD, but pkg was not found. Skipping package install."
    return 0
  fi

  local req=(
    labwc waybar swaybg swaync rofi swaylock
    papirus-icon-theme roboto-fonts-ttf librsvg2
    devel/py-pygobject gtk3 vim grim seatd
  )
  local opt=(
    vte3 slurp wl-clipboard wlr-randr wlrctl
    playerctl kdeconnect-kde
  )

  local to_install=()
  for pkg in "${req[@]}"; do
    if ! pkg info -e "$pkg" >/dev/null 2>&1; then
      to_install+=("$pkg")
    fi
  done

  if [ "${#to_install[@]}" -gt 0 ]; then
    log_info "FreeBSD/pkg: installing required packages: ${to_install[*]}"
    sudo pkg install -y "${to_install[@]}" || {
      log_warn "Batch FreeBSD pkg install reported warnings; trying packages individually..."
      for pkg in "${to_install[@]}"; do
        sudo pkg install -y "$pkg" >/dev/null 2>&1 || log_warn "FreeBSD/pkg: required package '$pkg' failed or unavailable."
      done
    }
  else
    log_info "FreeBSD/pkg: all required packages are already installed."
  fi

  local opt_install=()
  for pkg in "${opt[@]}"; do
    should_install_opt_pkg "$pkg" || continue
    if ! pkg info -e "$pkg" >/dev/null 2>&1; then
      opt_install+=("$pkg")
    fi
  done

  if [ "${#opt_install[@]}" -gt 0 ]; then
    log_info "FreeBSD/pkg: installing optional packages: ${opt_install[*]}"
    for pkg in "${opt_install[@]}"; do
      sudo pkg install -y "$pkg" >/dev/null 2>&1 || log_warn "Optional FreeBSD package '$pkg' failed or unavailable."
    done
  fi

  log_info "FreeBSD post-install setup reminders:"
  log_info "  1. Enable seatd:        sudo sysrc seatd_enable=YES && sudo service seatd start"
  log_info "  2. Video group:         sudo pw groupmod video -m \$USER"
  log_info "  3. GPU kernel module:   install drm-kmod and load i915kms / amdgpu / radeonkms"
  log_info "  4. Launch from TTY:     LIBSEAT_BACKEND=seatd XDG_RUNTIME_DIR=/tmp/runtime-\$(id -u) labwc"
}

install_packages() {
  local family
  family="$(detect_distro_family)"
  log_info "Detected distro family: $family"

  case "$family" in
    fedora)
      install_fedora
      ;;
    ubuntu)
      install_debian_family "Ubuntu"
      ;;
    mint)
      install_debian_family "Linux Mint"
      ;;
    debian)
      install_debian_family "Debian"
      ;;
    arch)
      install_arch
      ;;
    opensuse)
      install_opensuse
      ;;
    alpine)
      install_alpine
      ;;
    solus)
      install_solus
      ;;
    gentoo)
      install_gentoo
      ;;
    void)
      install_void
      ;;
    freebsd)
      install_freebsd
      ;;
    nixos)
      log_warn "NixOS is declarative; skipping imperative package installation."
      log_info "Add to configuration.nix environment.systemPackages:"
      log_info "  labwc waybar swaybg swaynotificationcenter rofi-wayland swaylock"
      log_info "  papirus-icon-theme roboto librsvg python3Packages.pygobject3 gtk3 vim"
      log_info "  vte brightnessctl wlrctl grim slurp wl-clipboard wtype wlr-randr networkmanager bluez pulseaudio kdePackages.kdeconnect-kde"
      ;;
    lfs)
      log_warn "Linux From Scratch detected; build dependencies from source before starting labwc:"
      log_info "  Required: wlroots, labwc, waybar, swaybg, swaync, rofi, swaylock, librsvg, gtk+3, pygobject3, vim"
      log_info "  Optional: vte, brightnessctl, wlrctl, grim, wlr-randr, NetworkManager, bluez, kdeconnect"
      ;;
    *)
      log_warn "Unrecognized distribution. Skipping automatic package installation (see README.md)."
      ;;
  esac
}

# --- Safe Daemon Shutdown (no broad pkill -f) ---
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

  if [ -f "$pidfile" ]; then
    local rem_pid
    rem_pid="$(tr -d '[:space:]' < "$pidfile" || true)"
    if [ -z "$rem_pid" ] || ! kill -0 "$rem_pid" >/dev/null 2>&1; then
      rm -f "$pidfile" "$sock"
    fi
  elif [ -S "$sock" ] || [ -e "$sock" ]; then
    rm -f "$sock"
  fi
}

# 1. Install packages strictly for detected distro
install_packages

# 2. Non-Overwriting Backup
BASE_BACKUP="$HOME/.config/material1-backup-$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="$BASE_BACKUP"
counter=1
while [ -e "$BACKUP_DIR" ]; do
  BACKUP_DIR="${BASE_BACKUP}-${counter}"
  counter=$((counter + 1))
done

log_info "Backing up existing configs to $BACKUP_DIR..."
mkdir -p "$BACKUP_DIR"
for dir in labwc waybar rofi swaync; do
  if [ -d "$HOME/.config/$dir" ]; then
    cp -a "$HOME/.config/$dir" "$BACKUP_DIR/$dir"
  fi
done
if [ -d "$APP_DIR" ]; then
  cp -a "$APP_DIR" "$BACKUP_DIR/material1-apps"
fi

# 3. Stop Old Daemons Before Replacing Files
stop_daemon "material1-launcher"
stop_daemon "material1-recents"

# 4. Install Configs, Theme, Icons, Apps, Desktop Entries
log_info "Installing Material Design 1 Tablet DE (MDE 1.0)..."
mkdir -p "$HOME/.config/labwc" "$HOME/.config/waybar" "$HOME/.config/rofi" "$HOME/.config/swaync"
mkdir -p "$HOME/.local/share/themes/Material1/openbox-3"
mkdir -p "$HOME/.local/share/wallpapers"
mkdir -p "$APP_DIR" "$ICON_DIR" "$DESKTOP_DIR"

cp "$SCRIPT_DIR/config/labwc/"* "$HOME/.config/labwc/"
cp "$SCRIPT_DIR/config/waybar/"* "$HOME/.config/waybar/"
cp "$SCRIPT_DIR/config/rofi/"* "$HOME/.config/rofi/"
cp "$SCRIPT_DIR/config/swaync/"* "$HOME/.config/swaync/"
cp "$SCRIPT_DIR/themes/Material1/openbox-3/themerc" "$HOME/.local/share/themes/Material1/openbox-3/themerc"
cp "$SCRIPT_DIR/assets/material1-wallpaper.svg" "$HOME/.local/share/wallpapers/material1-wallpaper.svg"
cp "$SCRIPT_DIR/assets/material1-lock.png" "$HOME/.local/share/wallpapers/material1-lock.png"
mkdir -p "$HOME/.config/swaylock"
sed "s|__HOME__|$HOME|g" "$SCRIPT_DIR/config/swaylock/config" > "$HOME/.config/swaylock/config"
cp "$SCRIPT_DIR/assets/icons/"*.svg "$ICON_DIR/"

# Remove deprecated legacy kdeconnect wrapper files
rm -f "$APP_DIR/material1-kdeconnect.py" "$DESKTOP_DIR/material1-kdeconnect.desktop"

cp "$SCRIPT_DIR/apps/"*.py "$APP_DIR/"
chmod 755 "$APP_DIR/"*.py
chmod 755 "$HOME/.config/labwc/autostart"

# Terminal-only launcher for MDEgears (no .desktop entry in App Drawer)
mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/mdegears" << 'GEARSEOF'
#!/usr/bin/env bash
exec python3 "$HOME/.local/share/material1-apps/material1-mdegears.py" "$@"
GEARSEOF
chmod 755 "$HOME/.local/bin/mdegears"

# Terminal-only launcher & distro SVG logos for mdefetch (no .desktop entry in App Drawer)
mkdir -p "$APP_DIR/distro-logos"
cp "$SCRIPT_DIR/assets/distro-logos/"*.svg "$APP_DIR/distro-logos/"
cat > "$HOME/.local/bin/mdefetch" << 'FETCHEOF'
#!/usr/bin/env bash
exec python3 "$HOME/.local/share/material1-apps/material1-mdefetch.py" "$@"
FETCHEOF
chmod 755 "$HOME/.local/bin/mdefetch"

python3 -m compileall -q "$APP_DIR" >/dev/null 2>&1 || log_warn "Bytecode pre-compilation reported warnings."

# Generate and verify desktop entries
for f in "$SCRIPT_DIR/desktop/"*.desktop; do
  out="$DESKTOP_DIR/$(basename "$f")"
  sed "s|__HOME__|$HOME|g" "$f" > "$out"
  chmod 644 "$out"
  if ! grep -q '^Type=Application' "$out" || ! grep -q '^Name=' "$out" || ! grep -q '^Exec=' "$out"; then
    log_err "Invalid desktop entry generated: $out"
    exit 1
  fi
  if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "$out" >/dev/null 2>&1 || log_warn "desktop-file-validate flagged warnings in $(basename "$out")"
  fi
done

if command -v gsettings >/dev/null 2>&1; then
  if [ -d /usr/share/themes/Materia ] || [ -d /usr/local/share/themes/Materia ] || [ -d "$HOME/.local/share/themes/Materia" ]; then
    gsettings set org.gnome.desktop.interface gtk-theme "Materia" >/dev/null 2>&1 || true
  fi
  if [ -d /usr/share/icons/Papirus ] || [ -d /usr/local/share/icons/Papirus ] || [ -d "$HOME/.local/share/icons/Papirus" ]; then
    gsettings set org.gnome.desktop.interface icon-theme "Papirus" >/dev/null 2>&1 || true
  fi
  gsettings set org.gnome.desktop.interface font-name "Roboto 10" >/dev/null 2>&1 || true
fi

# Install Wayland display manager session entry (SDDM / GDM / LightDM)
WAYLAND_SESSIONS_DIR="/usr/share/wayland-sessions"
if [ "$(uname -s 2>/dev/null || true)" = "FreeBSD" ]; then
  WAYLAND_SESSIONS_DIR="/usr/local/share/wayland-sessions"
fi
if [ -f "$SCRIPT_DIR/wayland-sessions/material-de.desktop" ]; then
  if [ -d "$WAYLAND_SESSIONS_DIR" ] || sudo mkdir -p "$WAYLAND_SESSIONS_DIR" >/dev/null 2>&1; then
    if sudo install -m 644 "$SCRIPT_DIR/wayland-sessions/material-de.desktop" "$WAYLAND_SESSIONS_DIR/material-de.desktop" >/dev/null 2>&1; then
      log_info "Installed Wayland session file: $WAYLAND_SESSIONS_DIR/material-de.desktop"
    else
      log_warn "Could not install $WAYLAND_SESSIONS_DIR/material-de.desktop (sudo required)."
    fi
  fi
fi

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$DESKTOP_DIR" >/dev/null 2>&1 || true
fi

# 5. Post-Install Verification
log_info "Verifying installation..."
MISSING_CMDS=()
for cmd in labwc waybar swaybg swaync swaync-client swaylock python3 vim; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    MISSING_CMDS+=("$cmd")
  fi
done
if [ "${#MISSING_CMDS[@]}" -gt 0 ]; then
  log_warn "Missing required commands: ${MISSING_CMDS[*]}"
fi

if ! python3 - << 'PYEOF' >/dev/null 2>&1
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gio, GdkPixbuf
PYEOF
then
  log_warn "Python GTK3 bindings (pygobject / gtk3) failed to import."
fi

for opt_cmd in wlrctl grim slurp wl-clipboard wtype wlr-randr nmcli bluetoothctl pactl brightnessctl powerprofilesctl kdeconnectd kdeconnect-cli gdbus dnf rpm pkexec rofi; do
  if command -v "$opt_cmd" >/dev/null 2>&1; then
    log_info "  [OK] $opt_cmd"
  else
    log_info "  [OPTIONAL MISSING] $opt_cmd"
  fi
done

# 6. Start Daemons Only In Active Graphical Session
if [ -n "${WAYLAND_DISPLAY:-}${DISPLAY:-}" ]; then
  if ! pgrep -x kdeconnectd >/dev/null 2>&1; then
    if [ -x /usr/libexec/kdeconnectd ]; then
      nohup /usr/libexec/kdeconnectd >/dev/null 2>&1 &
    elif [ -x /usr/local/libexec/kdeconnectd ]; then
      nohup /usr/local/libexec/kdeconnectd >/dev/null 2>&1 &
    elif command -v kdeconnectd >/dev/null 2>&1; then
      nohup kdeconnectd >/dev/null 2>&1 &
    fi
  fi
  nohup python3 "$APP_DIR/material1-launcher.py" --daemon >/dev/null 2>&1 &
  nohup python3 "$APP_DIR/material1-recents.py" --daemon >/dev/null 2>&1 &
  log_info "Started App Drawer and Recent Apps daemons."
else
  log_info "No active graphical session detected; daemons will start automatically when labwc launches."
fi

log_info "MDE 1.0 installation complete."
