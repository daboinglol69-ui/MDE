"""Runs install.sh against stub package managers in a throwaway HOME."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Real tools install.sh needs. Everything else is absent from PATH, so labwc and
# vim are always "missing" and no real package manager or sudo can be reached.
REAL_TOOLS = (
    "awk", "basename", "bash", "cat", "chmod", "cp", "date", "dirname", "env", "grep",
    "id", "mkdir", "rm", "sed", "sleep", "tr", "uname",
)

# family: (os-release ID, install command prefix, vim package, VTE package,
#          a required package to break, {stub command: script body})
FAMILIES = {
    "fedora": ("fedora", "dnf install -y", "vim-enhanced", "vte291", "rofi",
               {"dnf": "echo available", "rpm": "exit 1"}),
    "debian": ("debian", "apt-get install -y", "vim", "gir1.2-vte-2.91", "wlrctl",
               {"apt-get": "exit 0", "apt-cache": "exit 0", "dpkg-query": "exit 1"}),
    "arch": ("arch", "pacman -S --needed --noconfirm", "vim", "vte3", "swaync",
             {"pacman": "exit 1"}),
    "opensuse": ("opensuse-tumbleweed", "zypper --non-interactive install", "vim", "typelib-1_0-Vte-2_91", "rofi",
                 {"zypper": "exit 0", "rpm": "exit 1"}),
    "alpine": ("alpine", "apk add --no-cache", "vim", "vte3", "swaync",
               {"apk": "exit 1"}),
    "solus": ("solus", "eopkg install -y", "vim", "libvte", "swaync",
              {"eopkg": "exit 0"}),
    "gentoo": ("gentoo", "emerge --ask=n --noreplace", "app-editors/vim", "x11-libs/vte:2.91", "x11-misc/rofi",
               {"emerge": "exit 0", "portageq": "echo available"}),
    "void": ("void", "xbps-install -Sy", "vim", "vte3", "rofi",
             {"xbps-install": "exit 0", "xbps-query": "exit 1"}),
    "freebsd": ("freebsd", "pkg install -y", "vim", "vte3", "swaync",
                {"pkg": "exit 1"}),
}


class TestInstallPackages(unittest.TestCase):
    def _run(self, os_id, stubs, *args, broken=None):
        """Return (completed process, list of sudo command lines, HOME path)."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        bindir, home, runtime = tmp / "bin", tmp / "home", tmp / "run"
        for d in (bindir, home, runtime):
            d.mkdir()
        for tool in REAL_TOOLS:
            real = shutil.which(tool)
            self.assertIsNotNone(real, f"test needs {tool}")
            (bindir / tool).symlink_to(real)

        def stub(name, body):
            path = bindir / name
            path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
            path.chmod(0o755)

        log = tmp / "sudo.log"
        # Like a real package manager, fail the whole transaction over one bad name.
        fail = f'case " $* " in *" {broken} "*) exit 1 ;; esac' if broken else ""
        stub("sudo", f'echo "$*" >> "{log}"\n{fail}\nexit 0')
        stub("python3", f'exec "{sys.executable}" "$@"')
        stub("pgrep", "exit 1")
        for name, body in stubs.items():
            stub(name, body)

        os_release = tmp / "os-release"
        os_release.write_text(f"ID={os_id}\n", encoding="utf-8")
        env = {
            "PATH": str(bindir),
            "HOME": str(home),
            "USER": "mde-test",
            "XDG_RUNTIME_DIR": str(runtime),
            "MDE_OS_RELEASE": str(os_release),
        }
        res = subprocess.run(
            [str(bindir / "bash"), str(ROOT / "install.sh"), *args],
            capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, timeout=120,
        )
        lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        return res, lines, home

    def test_vim_and_vte_are_required_even_with_minimal(self):
        for family, (os_id, cmd, vim, vte, _broken, stubs) in FAMILIES.items():
            with self.subTest(family=family):
                res, lines, _home = self._run(os_id, stubs, "--minimal")
                installs = [ln.split() for ln in lines if ln.startswith(cmd + " ")]
                self.assertEqual(len(installs), 1, res.stderr)
                self.assertIn(vim, installs[0])
                self.assertIn(vte, installs[0])

    def test_one_bad_package_does_not_block_the_rest(self):
        for family, (os_id, cmd, vim, vte, broken, stubs) in FAMILIES.items():
            with self.subTest(family=family):
                res, lines, _home = self._run(os_id, stubs, "--minimal", broken=broken)
                self.assertIn(f"{cmd} {vim}", lines)
                self.assertIn(f"{cmd} {vte}", lines)
                self.assertIn(f"required package '{broken}' could not be installed", res.stderr)
                self.assertNotIn(f"'{vim}' could not be installed", res.stderr)

    def test_missing_core_components_end_in_a_clear_error(self):
        os_id, _cmd, _vim, _vte, _broken, stubs = FAMILIES["alpine"]
        res, _lines, home = self._run(os_id, stubs, "--minimal")
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("required components are still missing", res.stderr)
        self.assertIn("  - labwc", res.stderr)
        self.assertIn("  - vim", res.stderr)
        self.assertNotIn("installation complete", res.stdout)
        # The files are still installed, so only the packages need fixing.
        self.assertTrue((home / ".local/share/material1-apps/material1-mdevim.py").is_file())

    def test_bundled_fonts_are_installed(self):
        os_id, _cmd, _vim, _vte, _broken, stubs = FAMILIES["alpine"]
        _res, _lines, home = self._run(os_id, stubs, "--minimal")
        for font in (ROOT / "assets" / "fonts").glob("*.ttf"):
            self.assertTrue((home / ".local/share/fonts/material1" / font.name).is_file())


if __name__ == "__main__":
    unittest.main()
