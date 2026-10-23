from __future__ import annotations

import os
import platform
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

LABEL = "studio.novis.brief"


def _python_executable() -> Path:
    current = Path(sys.executable)
    if os.name == "nt":
        pythonw = current.with_name("pythonw.exe")
        if pythonw.exists():
            return pythonw
    return current


def _launch_command(root: Path) -> list[str]:
    return [str(_python_executable()), str(root / "start.py"), "--no-browser"]


def _linux_paths(home: Path) -> tuple[Path, Path]:
    return (
        home / ".config" / "systemd" / "user" / "novis-brief.service",
        home / ".config" / "autostart" / "novis-brief.desktop",
    )


def status(root: Path, home: Path | None = None) -> dict:
    root = Path(root).resolve()
    home = Path(home or Path.home())
    system = platform.system().lower()
    if system == "darwin":
        path = home / "Library" / "LaunchAgents" / f"{LABEL}.plist"
        return {
            "enabled": path.exists(),
            "platform": "macOS",
            "method": "LaunchAgent",
            "path": str(path),
            "description": "Novis Brief démarrera automatiquement à l’ouverture de votre session macOS.",
        }
    if system == "windows":
        enabled = False
        path = r"HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run\\NovisBrief"
        try:
            import winreg  # type: ignore
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
                winreg.QueryValueEx(key, "NovisBrief")
                enabled = True
        except (OSError, ImportError):
            pass
        return {
            "enabled": enabled,
            "platform": "Windows",
            "method": "Démarrage utilisateur",
            "path": path,
            "description": "Novis Brief démarrera automatiquement après votre connexion Windows.",
        }
    unit, desktop = _linux_paths(home)
    enabled = unit.exists() or desktop.exists()
    method = "systemd utilisateur" if unit.exists() else "Autostart XDG" if desktop.exists() else "systemd utilisateur"
    return {
        "enabled": enabled,
        "platform": "Linux",
        "method": method,
        "path": str(unit if unit.exists() or not desktop.exists() else desktop),
        "description": "Novis Brief démarrera automatiquement à l’ouverture de votre session Linux.",
    }


def enable(root: Path, home: Path | None = None) -> dict:
    root = Path(root).resolve()
    home = Path(home or Path.home())
    system = platform.system().lower()
    command = _launch_command(root)
    if system == "darwin":
        path = home / "Library" / "LaunchAgents" / f"{LABEL}.plist"
        path.parent.mkdir(parents=True, exist_ok=True)
        log_dir = root / "data"
        log_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "Label": LABEL,
            "ProgramArguments": command,
            "WorkingDirectory": str(root),
            "RunAtLoad": True,
            "KeepAlive": False,
            "ProcessType": "Background",
            "StandardOutPath": str(log_dir / "autostart.log"),
            "StandardErrorPath": str(log_dir / "autostart-error.log"),
        }
        with path.open("wb") as handle:
            plistlib.dump(payload, handle)
        return status(root, home)
    if system == "windows":
        try:
            import winreg  # type: ignore
        except ImportError as exc:
            raise RuntimeError("Le registre Windows n’est pas disponible.") from exc
        command_line = subprocess.list2cmdline(command)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            winreg.SetValueEx(key, "NovisBrief", 0, winreg.REG_SZ, command_line)
        return status(root, home)

    unit, desktop = _linux_paths(home)
    unit.parent.mkdir(parents=True, exist_ok=True)
    quoted = " ".join('"' + part.replace('"', '\\"') + '"' for part in command)
    unit.write_text(
        "[Unit]\n"
        "Description=Novis Brief\n"
        "After=network-online.target\n\n"
        "[Service]\n"
        f"WorkingDirectory={root}\n"
        f"ExecStart={quoted}\n"
        "Restart=on-failure\n"
        "RestartSec=5\n\n"
        "[Install]\n"
        "WantedBy=default.target\n",
        encoding="utf-8",
    )
    systemctl = shutil.which("systemctl")
    if systemctl:
        try:
            subprocess.run([systemctl, "--user", "daemon-reload"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run([systemctl, "--user", "enable", "novis-brief.service"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return status(root, home)
        except (OSError, subprocess.CalledProcessError):
            pass
    # Desktop-session fallback for distributions without a usable user systemd bus.
    desktop.parent.mkdir(parents=True, exist_ok=True)
    desktop.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Novis Brief\n"
        f"Exec={quoted}\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n",
        encoding="utf-8",
    )
    try:
        unit.unlink()
    except OSError:
        pass
    return status(root, home)


def disable(root: Path, home: Path | None = None) -> dict:
    root = Path(root).resolve()
    home = Path(home or Path.home())
    system = platform.system().lower()
    if system == "darwin":
        path = home / "Library" / "LaunchAgents" / f"{LABEL}.plist"
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return status(root, home)
    if system == "windows":
        try:
            import winreg  # type: ignore
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as key:
                try:
                    winreg.DeleteValue(key, "NovisBrief")
                except FileNotFoundError:
                    pass
        except (OSError, ImportError):
            pass
        return status(root, home)

    unit, desktop = _linux_paths(home)
    systemctl = shutil.which("systemctl")
    if unit.exists() and systemctl:
        try:
            subprocess.run([systemctl, "--user", "disable", "novis-brief.service"], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run([systemctl, "--user", "daemon-reload"], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
    for path in (unit, desktop):
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    return status(root, home)
