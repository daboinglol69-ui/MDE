# MDE 1.0 Testing & Verification Report

## Automated Static & Unit Tests Performed (Headless Sandbox)

The following checks were executed in a non-graphical Linux sandbox:

1. **Python Syntax Compilation (`py_compile`)**
   - `apps/material1_ui.py`
   - `apps/material1-launcher.py`
   - `apps/material1-recents.py`
   - `apps/material1-settings.py`
   - `apps/material1-discover.py`
   - `apps/material1-konsole.py`
   - `apps/material1-dolphin.py`
   - `apps/material1-mdeconnect.py`
   - `tests/test_mde_logic.py`

2. **Shell Script Syntax (`bash -n`)**
   - `install.sh`
   - `config/labwc/autostart`

3. **Configuration Validation**
   - XML well-formedness: `config/labwc/rc.xml`, `assets/material1-wallpaper.svg`, `assets/icons/*.svg`
   - JSON validity: `config/waybar/config-top.jsonc`, `config/waybar/config-bottom.jsonc`, `config/swaync/config.json`
   - Desktop-entry structure: all 5 `desktop/*.desktop` files verified for `Type=Application`, `Name=`, `Exec=`, `Icon=`, `Categories=`, `StartupWMClass=`

4. **Automated Unit Tests (`python3 -m unittest discover -s tests -v`)**
   - Color-scheme loading, atomic saving, fallback on invalid JSON/unknown names, and CSS generation for all 5 schemes.
   - Safe PID matching helper against `/proc/<pid>/cmdline`.
   - Launcher folder categorization (`Material DE`, `KDE Apps`, `Internet & Media`, `System`, `Other`) and deduplication.
   - Recent Apps `wlrctl` output parsing, MDE shell window filtering, collision-free snapshot keys for duplicate windows, MRU history ordering, and stale PNG pruning.
   - Settings `nmcli -t` escaped colon/backslash parsing, Wi-Fi deduplication by strongest signal, and `pactl` volume percentage extraction.
   - Discover DNF update parsing, DNF 4/5 search parsing (architecture stripping + header skipping), and RPM installed-package parsing.
   - MDE Connect D-Bus tuple/string/bool/battery parsing and `kdeconnect-cli -l` output parsing.

## Manual Tests Still Required on a Live Fedora Wayland Session

Because this sandbox has no Wayland compositor, GTK display server, D-Bus session, NetworkManager, Bluetooth, PipeWire, DNF, or physical phone, the following **were not executed** and must be verified on a live Fedora desktop:

- Running `./install.sh` on a fresh Fedora install and verifying `dnf` installation and post-install checks.
- Starting `labwc` from SDDM/TTY and verifying `swaybg`, dual `waybar` panels, `swaync`, and daemon startup without duplicate processes.
- Visual inspection of GTK3 CSS rendering, custom MD1 SVG icons, Nougat 2×2 circular folders, folder popup scrolling, and label wrapping on target resolution(s).
- Live multi-monitor behavior of `waybar` (`separate-outputs: true`) and `labwc` window snapping.
- Toggling Wi-Fi, Bluetooth, audio volume/mute, mic mute, screen brightness, power profile, touchpad settings, and dark-mode hint in Settings.
- Checking live DNF updates, search, install, remove, and `pkexec` authorization prompts in Discover.
- Taking and rendering live `grim` snapshots and focusing/closing/clearing windows via `wlrctl` in Recent Apps.
- Interactive PTY shell sessions, tab creation/closing, and exit handling in Konsole (`vte291`).
- Pairing, pinging, ringing, battery readout, file sharing, and SMS sending with a real phone via `kdeconnectd` in MDE Connect.
