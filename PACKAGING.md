# Packaging Material Design 1 Tablet DE (MDE 1.0.0)

- **Name:** `material1-tablet-de`
- **Version:** `1.0.0`
- **License:** MIT (see `LICENSE`)
- **Upstream build step:** None required (pure Python 3 + GTK3, shell scripts, SVG/PNG assets, and compositor/bar configs).

## Verification / `%check`

Run these headless checks in the package build root:

```bash
bash -n install.sh uninstall.sh config/labwc/autostart
python3 -m py_compile apps/*.py tests/*.py
python3 apps/material1-mdegears.py --headless-frames 60
python3 -m unittest discover -s tests -v
```

## File Layout for Packagers

Per-user installs run `./install.sh`. System packagers can stage files manually without running `sudo` or calling the host package manager:

- `apps/*.py` → application scripts (executable `0755`), e.g. `/usr/share/material1-apps/` or `~/.local/share/material1-apps/`
- `mdegears` wrapper (`exec python3 <app_dir>/material1-mdegears.py "$@"`) → `/usr/bin/mdegears` or `~/.local/bin/mdegears` (`0755`, **terminal-only — no `.desktop` entry**)
- `desktop/*.desktop` → replace `__HOME__` with the target prefix/home and install to `/usr/share/applications/` or `~/.local/share/applications/` (`0644`)
- `wayland-sessions/material-de.desktop` → `/usr/share/wayland-sessions/material-de.desktop` (`0644`)
- `assets/icons/*.svg` → `/usr/share/icons/material1/` or `~/.local/share/icons/material1/` (`0644`)
- `assets/fonts/*.ttf` → `/usr/share/fonts/material1/` or `~/.local/share/fonts/material1/` (`0644`), then run `fc-cache`
- `assets/material1-wallpaper.svg`, `assets/material1-lock.png` → `.../wallpapers/` (`0644`)
- `themes/Material1/openbox-3/themerc` → `.../themes/Material1/openbox-3/themerc` (`0644`)
- `config/{labwc,waybar,rofi,swaync,swaylock}/*` → default user configs (copy to `~/.config/` on first login or `/etc/skel/.config/`; replace `__HOME__` in `config/swaylock/config`; keep `config/labwc/autostart` executable `0755`)

## Runtime Dependencies

See `install.sh` for the exact per-distro package arrays covering Fedora (DNF), Debian/Ubuntu/Linux Mint (APT), Arch Linux (pacman + AUR `wlrctl`), Gentoo (Portage + GURU overlay), Void Linux (XBPS), NixOS, and LFS.

`vim` and VTE 2.91 (the GTK3 build, with its GObject introspection typelib) are hard dependencies: MDEvim and MDE Terminal cannot run without them.

## FreeBSD Notes
- Wayland session path: `/usr/local/share/wayland-sessions/material-de.desktop`
- Required runtime services/permissions on FreeBSD 14+:
  - `sudo sysrc seatd_enable=YES && sudo service seatd start`
  - `sudo pw groupmod video -m $USER`
  - `drm-kmod` loaded (`i915kms`, `amdgpu`, or `radeonkms`)
  - Launch from TTY: `LIBSEAT_BACKEND=seatd XDG_RUNTIME_DIR=/tmp/runtime-$(id -u) labwc`
