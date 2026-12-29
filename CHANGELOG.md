# Changelog

### Screen Sharing
- Added `mde-session.target`, so systemd treats MDE as a graphical session and the screen sharing portal can start.
- Added a Material Design 1 **Share your screen** dialog (`apps/material1-screenshare.py`), shown by `xdg-desktop-portal-wlr` when an app asks to share.
- `install.sh` installs the portal and PipeWire packages (unless `--minimal`) and configures them for MDE.

### Icon, Vim/VTE Install & Volume Key Fixes
- Status bar icons no longer show as boxes: bundled a small **MDE Symbols** font (`assets/fonts/`, installed to `~/.local/share/fonts/material1`) and replaced the full-width plus sign on the drawer, Files and Terminal buttons.
- Every app now sets a Wayland app ID matching its `.desktop` file, so **Recent Apps** shows the right icon instead of a broken image. Missing theme icons fall back to a similar icon.
- Replaced the nonexistent waybar module `wlr/window` with an icon-only `wlr/taskbar`.
- `install.sh` now requires `vim` and VTE on every distro (also with `--minimal`), retries packages one at a time if a batch fails, and exits with an error if `labwc`, `vim` or VTE is still missing. Corrected several package names.
- The volume and mute keys work again: labwc rejected the old inline commands, so they now call `apps/material1-volume.py`.

### Added Visnux to `mdefetch`
- Added `assets/distro-logos/visnux.svg` and the **Visnux** MD1 theme (`#558B2F` Light Green 800, `#33691E` Light Green 900, `#6D4C41` Brown 600 accent, `#F1F8E9` tint) to `apps/material1-mdefetch.py` (12 total distros, still no `generic.svg` / MDE Linux).

### `mdefetch` 512×512 Distro Icons (SVG) & Removed MDE Linux Entry
- Replaced placeholder distro logos with the **11 exact 512×512 icons** from `distro_icons.zip` (Fedora, Ubuntu, Linux Mint, Debian, Arch, openSUSE, Alpine, Gentoo, Void, NixOS, Solus), converted losslessly into `assets/distro-logos/*.svg`.
- Removed `generic.svg` and the **MDE Linux** entry from `DISTRO_THEMES` and `mdefetch`'s **PREVIEW DISTRO** cycle so only the 11 supported distros appear.

### Ordered Terminal Tabs & `mdefetch` (Terminal-Only)
- Updated **MDE Terminal** (`apps/material1-konsole.py`) with `_renumber_tabs()` and `ordered_tab_titles()` so tabs always stay strictly ordered (`Shell 1`, `Shell 2`, `Shell 3`, ...) whenever a middle tab is closed.
- Added **`mdefetch`** (`apps/material1-mdefetch.py`, `~/.local/bin/mdefetch`, **no `.desktop` entry**), a terminal-only Material Design 1 system fetch app with `--text`, `--distro <id>`, and `--headless` modes.
- Added 12 crisp geometric SVG distro logos under `assets/distro-logos/` (Fedora, Ubuntu, Linux Mint, Debian, Arch, openSUSE, Alpine, Gentoo, Void, NixOS, Solus, generic MDE) and matching MD1 color schemes.

### MDE Terminal Tab Numbering Fix
- Fixed **MDE Terminal** (`apps/material1-konsole.py`) using a monotonic tab counter that skipped closed numbers (e.g., `Shell 1`, `Shell 2`, close `Shell 2`, new tab → `Shell 3`). Added `next_shell_index()` to reuse the lowest closed positive tab number (`Shell 2` again).

### Recent Apps Single-Close Fix, Optional KDE Advanced & Extend/Duplicate Display
- Fixed **Recent Apps** (`apps/material1-recents.py`) closing logic with `build_close_cmd()` — refuses blank/bare selectors or MDE shell windows, omits empty `title:` arguments, removes only the clicked entry from history, and runs `wlrctl toplevel close` in a background thread.
- Hid the **KDE ADVANCED** header button in **Settings** (`apps/material1-settings.py`) by default and made it an opt-in toggle (`show_kde_advanced` in `~/.config/material1-settings.json`, default off).
- Added **MULTI-DISPLAY LAYOUT** (**EXTEND SCREENS** and **DUPLICATE / MIRROR**) to **Settings → Display & Brightness** using `wlr-randr`, picking the highest common resolution for mirroring and applying shared `0,0` positioning twice after 150 ms to work around `labwc` 0.20.x first-apply mirroring behavior.
- Updated `uninstall.sh` to remove `~/.config/material1-settings.json`.

### Expanded Distro Coverage & Optional `kdeconnectd` Flags (`install.sh`)
- Added **openSUSE** (`zypper`), **Alpine Linux / postmarketOS** (`apk`), and **Solus** (`eopkg`) installers with required + optional package lists (including `kdeconnectd`).
- Expanded `detect_distro_family()` for Bazzite, RHEL, Rocky, AlmaLinux, CentOS, Devuan, MX, Raspbian, Artix, SteamOS, openSUSE Leap/Tumbleweed/MicroOS/Slowroll, postmarketOS, and Solus.
- Added CLI flags for optional packages and `kdeconnectd`: `--with-optional` (default), `--without-optional`/`--minimal`, `--with-kdeconnect`, `--no-kdeconnect`, and `--help`.

### MD1 Ripple Effects, Motion Curves & Elevation Polish
- Translated Android **Material Design 1 XML** motion specs (`@interpolator/fast_out_slow_in`, `linear_out_slow_in`, `fast_out_linear_in`, and `RippleDrawable` `?attr/colorControlHighlight`) into pure Python + Cairo (`apps/material1_ui.py`): added `cubic_bezier_ease`, `compute_ripple_state`, `attach_ripple`, and `attach_ripples_recursive`.
- Wired pointer-tracked 60fps Cairo ripples (bounded 2dp corners on buttons, 28dp circular mask on FABs, 0% idle CPU) across **App Drawer**, **Recent Apps**, **Settings**, **Discover**, **Files**, **MDE Terminal**, **MDEvim**, **MDE Connect**, and **MDE Setup**, plus automatic hooks on `make_fab` and `make_appbar`.
- Added smooth `cubic-bezier(0.4, 0.0, 0.2, 1.0)` transitions, `:active` press layers, and accurate MD1 multi-layer key/ambient shadows (`2dp`/`4dp`/`6dp`/`8dp`/`12dp`) to `apps/material1_ui.py`, `config/waybar/style-top.css`, `config/waybar/style-bottom.css`, and `config/swaync/style.css`.
- Polished `config/labwc/rc.xml` with valid MD1-aligned options (`<placement><policy>center</policy></placement>`, `<dropShadowsOnTiled>no</dropShadowsOnTiled>`, and snapping overlay feedback).
- Fixed a missing `import sys` bug in `apps/material1_ui.py` (would have raised `NameError` if CSS loading ever warned).

### MDEgears (`mdegears`, terminal-only)
- Added **MDEgears** (`apps/material1-mdegears.py`), a lightweight GTK3 + Cairo interlocking 3-gear version of `glxgears` (no OpenGL/PyOpenGL/GLUT dependency).
- Launch only from terminal via `mdegears` (installed to `~/.local/bin/mdegears` with no `.desktop` entry in **App Drawer**).
- Keys `1`–`5` switch **materialui.co/colors** palettes (Classic RGB, Indigo & Pink, Amber & Orange, Teal & Cyan, Deep Purple); `Space` pauses, `+`/`-` adjusts speed, `Q`/`Esc` quits. Prints `glxgears`-style FPS stats to stdout every 5s.

### Pure Vim MDEvim & Custom MD1 Directory Picker
- Switched **MDEvim**'s app bar actions (`apps/material1-mdevim.py`) to pure Vim commands (`NEW [:enew]`, `OPEN [:e]`, `NAME [:f]`, `SAVE [:w]`, `SAVE AS [:w /dir]`) and removed GUI `Ctrl+N`/`Ctrl+O`/`Ctrl+S`/`Ctrl+Shift+S` overrides (keeping Konsole-style `Ctrl+Shift+C`/`Ctrl+Shift+V`).
- Replaced `Gtk.FileChooserDialog` in **MDEvim** with a custom, lightweight **MD1 Green directory/file picker** showing a live Vim command preview (e.g. `:w /path/to/file.txt`), then executing `:w`, `:e`, or `:file` directly in Vim.

### MDEvim Name Document Button (`:file`)
- Added a **NAME** button (`NAME  [:f]` in **SHOW KEYS** mode) to **MDEvim**'s app bar (`apps/material1-mdevim.py`). Opens a compact **Name Document** dialog with filename input and folder picker, then runs Vim's `:file <path>` command so `:w` and `:wq` work immediately without `E32: No file name`.

### SwayNC Contrast, Auto-Unmute Volume Keys & MD1 Lock Screen
- Fixed invisible white-on-white **Do Not Disturb** (and volume/backlight) labels in `config/swaync/style.css` by explicitly setting `color: #212121` on `.widget-dnd label`, `.widget-volume label`, and `.widget-backlight label`.
- Fixed `XF86AudioRaiseVolume` in `config/labwc/rc.xml` so pressing Volume Up automatically **unmutes** (`wpctl set-mute @DEFAULT_AUDIO_SINK@ 0` / `pactl set-sink-mute @DEFAULT_SINK@ 0`) before raising volume (still capped at **100%**).
- Added a default **Material Design 1** lock screen: `assets/material1-lock.png` (1920×1080 layered Indigo/Teal/Pink geometric wallpaper) and stock-compatible `config/swaylock/config`, wired into both SwayNC's **Lock** button and `W-l` in `labwc`, plus `install.sh` / `uninstall.sh`.

### MDE Setup Tab Contrast, Clean Bottom Bar & Recent Apps Dependencies
- Fixed white-on-white tabs in **MDE Setup** (`apps/material1-postinstall.py` now uses `m1-tabs-drawer`, and added `.m1-tabs` alias in `apps/material1_ui.py`).
- Removed `wlr/taskbar` from `config/waybar/config-bottom.jsonc` so open apps (like **MDE Terminal**) don't clutter the bottom nav bar and appear only in **Recent Apps**.
- Moved `wlrctl` and `grim` into **required** packages in `install.sh` for Fedora and Ubuntu/Mint/Debian so **Recent Apps** works out of the box.

### MDE Setup Refinement (Keep MDE Suite + KDE/GNOME Tab)
- Updated **MDE Setup** (`apps/material1-postinstall.py`) so all 8 built-in MDE apps stay preinstalled and enabled together (not removable).
- Added a dedicated **KDE / GNOME** tab to reversibly disable leftover Plasma/GNOME background daemons (`baloo_file`, `kwalletd6`, `kalendarac`, `DiscoverNotifier`, `kaccess`, `gnome-software`, `evolution-alarm-notify`, `tracker-miner-fs-3`, `gnome-keyring-daemon`) via user-only `~/.config/autostart/*.desktop` `Hidden=true` overrides (`X-MDE-Override=true`), plus **RESTORE / LATER** and a **FINISH SETUP** button that saves and closes.

### MDE Setup Post-Installer (`apps/material1-postinstall.py`)
- Added **MDE Setup**, a Material Design 1 post-installer (`desktop/material1-postinstall.desktop`, `assets/icons/mde-setup.svg`) with 3 tabs: **DAILY APPS** (toggle optional MDE apps without deleting them, plus install/remove common daily apps via the host distro's package manager), **BACKGROUND** (toggle optional autostart daemons: `kdeconnectd`, `nm-applet`, `swaync`, preloaded App Drawer/Recent Apps daemons, and polkit agent), and **RESTORE / LATER** (one-tap restore for anything you disabled).
- Updated `config/labwc/autostart` with an `mde_enabled` helper reading `~/.config/material1-autostart-disabled` and auto-launches **MDE Setup** once on first login if `~/.config/material1-postinstall.json` does not exist yet.

### MD1 File Chooser Dialogs & MDEvim App Bar Keys Mode
- Added **Material Design 1** styling for native GTK3 `GtkFileChooserDialog` (Open / Save As) in `apps/material1_ui.py` (primary-colored headerbar, flat white sidebar with MD1 selection highlight, styled pathbar tabs, clean `treeview` headers, and raised accent **Save**/**Open** buttons), plus an `m1-filechooser-green` override in **MDEvim**.
- Extended **MDEvim**'s **SHOW KEYS** mode to the appbar buttons (`NEW  [Ctrl+N]`, `OPEN  [Ctrl+O]`, `SAVE  [Ctrl+S]`, `SAVE AS  [Ctrl+Shift+S]`) and wired up the matching `Ctrl+N`, `Ctrl+O`, `Ctrl+S`, and `Ctrl+Shift+S` keyboard shortcuts.

### MDEvim Interactive Guide
- Added a collapsible **GUIDE** toggle button next to **SHOW KEYS** in **MDEvim** (`apps/material1-mdevim.py`). Opening it displays 3 interactive cards explaining the most confusing commands in the active category tab (**MODES**, **EDIT**, **NAVIGATE**, **SEARCH**, **FILE**, **WINDOWS**), updating live as you switch tabs, each with a **TRY IT** button that sends the command directly into Vim.

### MDE Connect UI Overflow & SMS Parser Fix
- Fixed horizontal overflow in **MDE Connect** (`apps/material1-mdeconnect.py`): locked the `Gtk.ScrolledWindow` to vertical-only scrolling (`NEVER`/`AUTOMATIC`), added `WORD_CHAR` wrapping, `max_width_chars`, and ellipsizing on thread cards/headers/banners, and hid the yellow refresh FAB on the **MESSAGES** tab so it no longer overlaps the bottom **REPLY** button.
- Replaced regex-based `parse_conversations_dbus()` with a balanced-parenthesis GVariant parser supporting nested tuples, double-quoted message bodies, and `a(s)` address arrays, fixing duplicated/raw `", [(` text inside message cards.
- Clarified **RCS** support in the **MESSAGES** tab subtitle (`kdeconnectd` exposes SMS/MMS threads; RCS only appears when mirrored by Android's messaging provider).

### Volume Cap & MDEvim Toolbar Upgrade
- Capped system volume at **100%**: set `"max-volume": 100` and `"scroll-step": 2` on Waybar's `pulseaudio` module (`config/waybar/config-top.jsonc`), added capped `XF86AudioRaiseVolume` / `XF86AudioLowerVolume` / `XF86AudioMute` bindings in `config/labwc/rc.xml` (`wpctl -l 1.0` with `pactl` fallback), and clamped Settings' volume slider apply handler (`max(0, min(100, ...))`).
- Upgraded **MDEvim** (`apps/material1-mdevim.py`) with horizontally scrollable category tabs (**MODES**, **EDIT**, **NAVIGATE**, **SEARCH**, **FILE**, **WINDOWS**), a horizontally scrollable action bar per category, and a **SHOW KEYS** toggle button that reveals each button's Vim shortcut inline (e.g. `UNDO  [u]`, `REDO  [Ctrl+r]`, `SAVE  [:w]`).

## MDE 1.0 — Release Readiness Audit

### Installer (`install.sh`)
- Replaced broad `pkill -f` termination with graceful Unix-socket `QUIT` commands and PID-file verification against `/proc/<pid>/cmdline`.
- Added private per-user runtime directory (`$XDG_RUNTIME_DIR/material1` with `0700` permissions, fallback `/tmp/material1-$USER`).
- Added strict `/etc/os-release` distro auto-detection (`detect_distro_family`) so only the matching package manager runs: **Fedora** (`dnf`), **Ubuntu/Mint/Debian** (`apt-get`), **Arch** (`pacman`), **Gentoo** (`emerge`), **Void** (`xbps-install`), with safe skip/guidance messages for **NixOS** and **LFS**.
- Separated **required** vs. **optional** packages per distro and skipped unavailable optional packages (such as `materia-gtk-theme`) without aborting.
- Added post-install verification for required binaries, Python GTK3 bindings (`gi`, `Gtk 3.0`, `Gio`, `GdkPixbuf`), optional utilities, and desktop-entry validity.
- Made backup directory names collision-safe (`-1`, `-2`, ... suffix if run within the same second) and included existing `material1-apps/`.
- Removed legacy `material1-kdeconnect.py` and `material1-kdeconnect.desktop` files automatically.
- Started daemons automatically only when a graphical session (`WAYLAND_DISPLAY` or `DISPLAY`) is active.

### Shared UI & Theme (`apps/material1_ui.py`)
- Deferred GTK/Gdk imports so pure-Python helpers and CSS generation work headlessly in automated tests.
- Applied active color scheme consistently across all MDE apps (`m1-appbar`, `m1-btn-raised`, `m1-btn-flat`, `m1-fab`, `m1-nav-item-active`, `switch:checked`, `scale`, `entry:focus`) while preserving semantic app accents (Teal for Discover, Blue Grey for Konsole, Amber/Orange/Yellow for MDE Connect).
- Added atomic writes for `~/.config/material1-scheme.json`.
- Added shared `m1-status-error`, `m1-status-ok`, and `m1-status-warn` banner styles and `progressbar` styling.
- Added `notify_all_daemons("RELOAD_THEME")` so theme changes update both App Drawer and Recent Apps.
- Added `set_window_icon()` for custom MD1 SVG window icons.

### Recent Apps (`apps/material1-recents.py`)
- Replaced bare `app_id` screenshot filenames with collision-resistant SHA-256 keys (`app_id + title + occurrence`).
- Added MRU (most-recently-used) window ordering history and automatic removal of closed windows.
- Added stale `.png` snapshot pruning from the private runtime snaps folder.
- Added explicit filtering (`is_mde_shell_window`) so MDE's own shell/overlay windows are never shown or closed by `CLEAR ALL`.
- Added graceful error messages when `wlrctl` or `grim` is missing or fails.
- Added `QUIT`, `PING`, and `RELOAD_THEME` socket commands plus PID file management.

### Settings (`apps/material1-settings.py`)
- Added proper `nmcli -t` colon/backslash unescaping (`parse_nmcli_terse_line` / `parse_wifi_list`) and signal-strength deduplication.
- Synchronized Wi-Fi and Bluetooth switches with actual system state using a programmatic-update guard and rollback on failure.
- Guarded all asynchronous `GLib.idle_add` callbacks against destroyed GTK windows.
- Added inline status/error banners on pages for missing utilities (`nmcli`, `bluetoothctl`, `pactl`, `brightnessctl`, `wlr-randr`, `powerprofilesctl`, `timedatectl`) and failed commands.
- Added backlight hardware detection (`/sys/class/backlight/*`) and debounced volume/brightness sliders.
- Broadcasted color-scheme updates to all running MDE daemons.

### Discover (`apps/material1-discover.py`)
- Added `/etc/os-release` distro auto-detection (`detect_distro_family`, matching `install.sh` with `MDE_OS_RELEASE` override) so Discover calls only the host distro's native package manager.
- Added multi-distro repository search, installed-package listing, update checking, and `pkexec` install/remove/upgrade support across **Fedora** (`dnf`/`rpm`), **Ubuntu / Linux Mint / Debian** (`apt`/`apt-cache`/`dpkg-query`/`apt-get`), **Arch** (`pacman`/`checkupdates`), **Gentoo** (`emerge`/`qlist` with `/var/db/pkg` fallback), **Void** (`xbps-query`/`xbps-install`/`xbps-remove`), and read-only **NixOS** (`nix search nixpkgs`).
- Added pure-Python parsers for every supported distro backend (`parse_dnf_*`, `parse_rpm_installed`, `parse_apt_*`, `parse_pacman_*`, `parse_gentoo_*`, `parse_xbps_*`).
- Added an explicit **`SEARCH`** button next to the app-bar entry and fixed the **`SEARCH`** tab so clicking it runs the current query immediately or focuses the search bar with a prompt card.
- Added a concurrency lock (`_busy`), pulsing `Gtk.ProgressBar`, clear success/failure banners, and graceful guards when package managers or `pkexec` are unavailable.

### App Drawer (`apps/material1-launcher.py`)
- Added PID file + `PING`/`QUIT` daemon handling to guarantee single-instance execution.
- Added 60ms search debouncing and empty-result messaging.
- Direct-loads `~/.local/share/applications/material1-*.desktop` and deduplicates against `Gio.AppInfo.get_all()`.
- Added explicit `Gio.FileIcon` SVG scaling via `GdkPixbuf` with `application-x-executable` fallback for missing icons.
- Added scrollable folder popup card so large folders do not clip off-screen.
- Preserved Android 7 Nougat circular 2×2 folder icons and wrapping multi-line labels.

### MDE Connect (`apps/material1-mdeconnect.py`)
- Fixed `GLib.idle_add` infinite-loop freeze (callback now explicitly returns `False`).
- Added `/usr/bin/kdeconnectd` detection alongside `/usr/libexec/kdeconnectd`, plus D-Bus reachability check.
- Added clean error reporting for unavailable D-Bus, missing CLI tools, failed actions, empty SMS inputs, and missing files.
- Added non-blocking worker threads for all daemon, pair, unpair, ping, ring, file-share, and SMS actions.
- Preserved the Amber/Orange/Yellow `materialui.co/colors` aesthetic with no KDE GUI wrapper.

### MDE Terminal (`apps/material1-konsole.py`) & Files (`apps/material1-dolphin.py`)
- Renamed docstring/metadata back to **MDE Terminal** (window title, appbar, and `.desktop` `Name=` all match `MDE Terminal`).
- Added Konsole-style keyboard shortcuts: `Ctrl+Shift+C` / `Ctrl+Insert` (copy via `Vte.Format.TEXT`), `Ctrl+Shift+V` / `Shift+Insert` (paste), `Ctrl+Shift+T` (new tab), and `Ctrl+Shift+W` (close active tab), plus a right-click context menu.
- Fixed tab closing so `×` and `Ctrl+Shift+W` send `SIGHUP` to live child shells, focus the remaining tab, and close the window cleanly when the last tab closes (instead of respawning).
- Used the active scheme accent for the VTE cursor color.
- Moved the non-VTE fallback shell command runner onto a background thread with timeout.
- Added inline error banners and safe `os.scandir`/`stat`/`gio trash` error handling in Files.

### Desktop Integration (`config/*`, `desktop/*`)
- Made `config/labwc/autostart` duplicate-safe with `pgrep -x` guards and Fedora/Debian polkit agent detection.
- Updated `config/labwc/rc.xml` keybindings to use `sh -c` for reliable `$HOME` expansion.
- Added `StartupWMClass`, `NoDisplay=false`, `Hidden=false`, and custom MD1 SVG icon paths to all five `.desktop` entries.

### MDEvim (`apps/material1-mdevim.py`)
- Added **MDEvim**, a Material Design 1 graphical Vim text editor in the **Material DE** folder (`desktop/material1-mdevim.desktop`, green SVG icon `assets/icons/mde-vim.svg`).
- Added MD1 Green app bar (`.m1-appbar-green` / `.m1-tabs-green` in `material1_ui.py`) with `NEW`, `OPEN`, `SAVE`, `SAVE AS`, and a Vim quick-action bar (`ESC`, `INSERT`, `UNDO`, `REDO`, `FIND`, `:w`, `:wq`, `:q!`).
- Embeds real `vim` via VTE 2.91 with a generated MD1 config (`mdevim.vim` in the runtime directory, leaving `~/.vimrc` untouched), Konsole-style `Ctrl+Shift+C`/`V` shortcuts, and clear missing-dependency banners.
- Added Vim to `install.sh` across all supported distros (`vim-enhanced` on Fedora, `vim` on Ubuntu/Mint/Debian/Arch/Void, `app-editors/vim` on Gentoo) and to post-install verification.

### Fedora DNF Lock Fix (`install.sh`)
- Batched optional Fedora package installs into a single `sudo dnf install -y --skip-unavailable` transaction (with `--skip-broken` fallback for DNF 4) instead of running per-package `dnf -q list --available` + `dnf install` loops that caused repository lock contention.
- Added an upfront warning when another `dnf`/`dnf5` process is already running.

### GTK3 / GDK3 Namespace Pin Fix (Python 3.15 / Fedora)
- Added `gi.require_version("Gdk", "3.0")` before `gi.require_version("Gtk", "3.0")` across all apps in `apps/` so systems with both GDK 3.0 and GDK 4.0 installed do not accidentally load `Gdk 4.0` first and crash on import.
- Added `test_gdk3_pinned_before_import` regression check to `tests/test_mde_logic.py`.

### Back Button, Waybar Taskbar Cleanup & Recents Non-Blocking Fix
- Added `apps/material1-back.py` and wired the bottom-bar Back triangle (`◁`) to step back inside open MDE overlays (dismiss Recent Apps, close App Drawer folder popup, clear search, return to `FOLDERS & APPS`, or hide drawer) and send `Escape` via `wtype` to focused apps.
- Added `wlr/taskbar` `ignore-list` entries in `config/waybar/config-bottom.jsonc` and `GLib.set_prgname()` calls in App Drawer / Recent Apps so MDE shell daemons stop cluttering the taskbar with generic Wayland icons.
- Moved `grim` snapshot capture in `apps/material1-recents.py` off the socket handler into a background thread after showing the window so `grim` can no longer stall or break opening Recent Apps.
- Added `wtype` to optional packages in `install.sh`.

### Screenshots & SwayNC Notification Styling
- Added `apps/material1-screenshot.py` (saves to `~/Pictures/Screenshots/mde-YYYYMMDD-HHMMSS.png` via `grim`, supports `--region` with `slurp`, copies to clipboard with `wl-copy`, notifies via `notify-send`).
- Added top-bar screenshot button (`custom/screenshot` in `config/waybar/config-top.jsonc`: left-click full screen, right-click region) and `labwc` keybindings (`Print`, `Super + Shift + S`).
- Fixed SwayNC dark-on-white notification layering in `config/swaync/style.css` by styling inner `.notification`, `.notification-default-action`, `.notification-content`, `.summary`, `.body`, `.notification-action`, and `.close-button` elements in light Material Design 1 (`#FFFFFF` / `#212121` / `#3F51B5`) while keeping `.floating-notifications` and `.notification-background` transparent.
- Added `slurp` and `wl-clipboard` to optional packages in `install.sh`.

### MDE Connect UI Expansion & SMS Conversations Viewer
- Added a **`DEVICES` summary bar** (discovered count, paired online count, daemon state) and live **battery progress bars** inside each reachable paired device card.
- Added a dedicated **`MESSAGES (SMS)`** tab querying `org.kde.kdeconnect.device.conversations` (`requestAllConversationThreads` + `activeConversations`) over D-Bus with `parse_conversations_dbus()`.
- Added one-tap **`REPLY`** buttons on conversation cards that auto-fill the phone number in the inline SMS composer so users don't have to guess numbers.

### FreeBSD Port
- Added `freebsd` detection and `install_freebsd()` in `install.sh` using verified FreeBSD `pkg` names (`labwc`, `waybar`, `swaybg`, `swaync`, `rofi`, `swaylock`, `papirus-icon-theme`, `roboto-fonts-ttf`, `librsvg2`, `devel/py-pygobject`, `gtk3`, `vim`, `grim`, `seatd`, plus optional `vte3`, `slurp`, `wl-clipboard`, `wlr-randr`, `wlrctl`, `playerctl`, `kdeconnect-kde`), honoring `--without-optional`/`--minimal`/`--no-kdeconnect`.
- Installed/removed Wayland session entries under `/usr/local/share/wayland-sessions/material-de.desktop` on FreeBSD, and checked `/usr/local/share/` and `/usr/local/libexec/kdeconnectd`.
- Replaced Linux-only `/proc` assumptions with portable `kill -0` / `ps -p <pid> -o args=` fallbacks in `install.sh`, `uninstall.sh`, and `apps/material1_ui.py`.
- Added FreeBSD `sysctl` + `pkg info -q` system-spec fallbacks in `apps/material1-mdefetch.py`.
- Added FreeBSD `pkg` search/installed/update backend in `apps/material1-discover.py`.

### FreeBSD Bug Audit & mdefetch Logo
- Added user-provided FreeBSD logo (`assets/distro-logos/freebsd.svg`, lossless 512×512 PNG-wrapped SVG) and exact MD1 Red palette (`#D32F2F`, `#B71C1C`, `#FF5252`, `#FFEBEE`, `#C62828`) to `mdefetch` (`DISTRO_THEMES` + `detect_distro_key()`). Now **13 distros**.
- Fixed `apps/material1-discover.py`: added missing `"freebsd": "FreeBSD (pkg)"` entry in `BACKEND_LABELS`, treated `pkg search` exit code `1` with empty stdout as zero results (instead of error), and aligned `parse_freebsd_search()` docstring.
- Cleaned up inline `import re, time` in `apps/material1-mdefetch.py` to top-level imports.
