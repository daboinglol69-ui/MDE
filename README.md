# Material Design 1 Tablet DE (MDE 1.0)

**A desktop environment for your desktop computer that feels like a tablet.**

An Android 7 (Nougat)-inspired **Material Design 1** Linux desktop environment built on Wayland (`labwc`, `waybar`, `swaync`, `swaylock`, `swaybg`) with lightweight native Python 3 + GTK3 applications.

Built to feel like a 2016 Material Design tablet without the RAM overhead of a full Plasma or GNOME session.

## What's Inside

| App | File | What it does |
| --- | --- | --- |
| **App Drawer** | `material1-launcher.py` | Single-instance Unix-socket daemon with Android 7 circular 2×2 folders (**Material DE**, **KDE Apps**, **Internet & Media**, **System**), debounced search, custom MD1 SVG icons, and live theme reloading. |
| **Recent Apps** | `material1-recents.py` | Single-instance Android 7 Tablet overview cards with MRU window history, non-colliding `grim` snapshots via `wlrctl`, stale screenshot pruning, and shell-window protection on `CLEAR ALL`. |
| **Settings** | `material1-settings.py` | 9-page system settings app (Wi-Fi & Network, Bluetooth, Sound, Display & Brightness, Power & Battery, Mouse & Touchpad, Appearance, Date & Time, About Tablet). |
| **Discover** | `material1-discover.py` | Multi-distro software center (`UPDATES`, `INSTALLED`, `SEARCH`) auto-detecting DNF/RPM, APT/DPKG, Pacman, Portage/emerge, and XBPS (plus read-only NixOS search), with explicit `SEARCH` button, progress bar, concurrency lock, and inline error reporting. |
| **MDE Terminal** | `material1-konsole.py` | Multi-tab VTE (`vte291`) terminal using the Material Blue Grey palette (`#263238`) with Konsole-style `Ctrl+Shift+C`/`V`/`T`/`W` shortcuts and closable tabs. |
| **MDEvim** | `material1-mdevim.py` | Material Design 1 graphical Vim text editor (Green `#388E3C` app bar, `NEW`/`OPEN`/`SAVE`/`SAVE AS`, touch quick-mode bar, embedded real `vim`). |
| **Files** | `material1-dolphin.py` | Native file manager with Papirus MIME-type icons, Places sidebar, Trash action, and New Folder FAB. |
| **MDE Connect** | `material1-mdeconnect.py` | Native Amber/Orange/Yellow UI talking directly to `kdeconnectd` over D-Bus (`org.kde.kdeconnect`) with `kdeconnect-cli` fallback—no KDE GUI wrapper. |

## Color Schemes (`materialui.co/colors`)

Switch live from **Settings → Appearance** (updates Settings, App Drawer, and Recent Apps immediately):

- **Classic Blue (Default)** — Indigo 500 `#3F51B5` + Pink A200 `#FF4081`
- **Red** — Red 500 `#F44336` + Pink subtones
- **Amber** — Amber 700 `#FFA000` + Yellow & Orange subtones
- **Light Blue** — Light Blue 500 `#03A9F4` + Cyan & Blue subtones
- **Purple** — Purple 500 `#9C27B0` + Deep Purple & Indigo

## Installation

```bash
chmod +x install.sh
./install.sh
```

`install.sh` backs up your existing `labwc`, `waybar`, `rofi`, `swaync`, and `material1-apps` folders to a timestamped directory, reads `/etc/os-release`, and runs **only** your distro's matching package manager:

- **Fedora / Nobara / Ultramarine** — `dnf` / `rpm`
- **Ubuntu / Linux Mint / Debian** — `apt-get` / `dpkg`
- **Arch / Manjaro / EndeavourOS / CachyOS** — `pacman` (`wlrctl` is optional in the AUR: `yay -S wlrctl`)
- **Gentoo** — `emerge --noreplace` (`gui-apps/swaync` comes from the GURU overlay)
- **Void Linux** — `xbps-install`
- **NixOS** — skips imperative installs and prints the `environment.systemPackages` list
- **LFS** — skips package installation and prints the source-build dependency list

`vim` and VTE 2.91 are required on every distro, including with `--minimal`: MDEvim and MDE Terminal cannot run without them. If installing everything together fails, `install.sh` retries packages one at a time and names each one it could not install. It exits with an error if `labwc`, `vim`, or VTE is still missing at the end.

### Fedora Package Reference

Required:
```bash
sudo dnf install labwc waybar swaybg SwayNotificationCenter rofi swaylock papirus-icon-theme google-roboto-fonts librsvg2 python3-gobject gtk3 vim-enhanced vte291 wlrctl grim
```

Optional:
```bash
sudo dnf install brightnessctl slurp wl-clipboard wtype wlr-randr NetworkManager bluez pulseaudio-utils kde-connect
```

## Good to Know & Tips

- **Use the KDE Connect app on your phone for MDE Connect.** Pretty ironic—but MDE Connect uses `kdeconnectd` under the hood so you don't have to install a separate phone app or wait for a reimplementation of the KDE Connect protocol.
- **Keep both devices on the same Wi-Fi** (and if your firewall is strict on Fedora, open KDE Connect's TCP/UDP ports `1714-1764`).
- **Want live app previews in Recent Apps?** Make sure `wlrctl` and `grim` are installed. Without them, Recent Apps degrades cleanly with a helpful notice instead of crashing.
- **Launching MDE**: Log out and pick **Material DE (MDE)** from SDDM/GDM/LightDM (`/usr/share/wayland-sessions/material-de.desktop`), or launch `labwc` from a TTY. Autostart handles `swaybg`, both `waybar` panels, `swaync`, `kdeconnectd`, and the persistent App Drawer / Recent Apps daemons without duplicates.
- **Check live RAM usage**: Run `free -h` and `ps -eo rss,comm --sort=-rss | head -n 15` in **MDE Terminal**.

## Keybindings (`labwc`)

| Shortcut | Action |
| --- | --- |
| `Super + Space` | Toggle App Drawer |
| `Alt + Tab` | Toggle Recent Apps Overview |
| `Super + N` | Toggle Notifications & Quick Settings (`swaync`) |
| `Super + L` | Lock screen (`swaylock`) |
| `Print` | Full-screen screenshot (`~/Pictures/Screenshots/`) |
| `Super + Shift + S` | Region screenshot (`slurp` + `grim`, copies via `wl-copy` if installed) |
| `Super + Left / Right` | Snap window left / right |
| `Super + Up / Down` | Maximize / Minimize window |
| `Alt + F4` | Close active window |

## Troubleshooting

- **`No match for argument: materia-gtk-theme` on Fedora**: `materia-gtk-theme` was orphaned on newer Fedora releases. `install.sh` treats it as optional and skips it—MDE's built-in Material 1 CSS styles all MDE apps anyway.
- **Missing `labwc` on older Debian / Ubuntu / Mint**: Debian 13 (Trixie) and Ubuntu 24.04 (`universe`) or newer include `labwc`; older releases need a backport or source build.
- **MDE Connect says `DAEMON STOPPED`**: Open the **DAEMON STATUS** tab and click **START DAEMON** (or run `kdeconnectd &`). Confirm `kde-connect` is installed and reachable on the session D-Bus.
- **Discover package search / backends**: Discover auto-detects `/etc/os-release` and calls only the host distro's native package manager (`dnf`/`rpm`, `apt`/`apt-cache`/`dpkg-query`, `pacman`, `emerge`/`qlist`, `xbps-query`/`xbps-install`, or read-only `nix search nixpkgs`). Ensure the distro's CLI tools and `pkexec` (for installs/removals/upgrades) are installed.
- **App Drawer / Recents feel stuck after an edit**: Re-run `./install.sh`—it gracefully sends `QUIT` over the private Unix sockets in `$XDG_RUNTIME_DIR/material1/` and restarts both daemons cleanly (no broad `pkill -f`).

## Repository Layout

```text
material1-tablet-de/
├── apps/          # Native Python 3 + GTK3 apps & shared material1_ui.py
├── assets/        # Wallpaper SVG and custom Material Design 1 app icons
├── config/        # labwc, waybar, swaync, and rofi configs
├── desktop/       # Freedesktop .desktop entries with custom SVG icons
├── tests/         # Headless unit & static-config tests
├── themes/        # Openbox-3 / labwc window decoration theme (Material1)
├── wayland-sessions/ # Display manager session file (SDDM / GDM / LightDM)
├── install.sh     # Distro-detecting installer & safe daemon manager
├── CHANGELOG.md   # Detailed MDE 1.0 audit & release notes
├── TESTING.md     # Static checks performed vs. live Wayland test checklist
└── README.md
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

See `TESTING.md` for what is covered by headless checks vs. what requires a live Wayland session, and `CHANGELOG.md` for the full MDE 1.0 bug-fix log.
