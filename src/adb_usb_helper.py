"""Cross-platform ADB USB wired mirror helper.

Detects connected Android devices over USB, sets up `adb reverse tcp:<port> tcp:<port>`
for wired communication, and auto-launches the IR Mirror app (`com.nidhay.irmirror`).
"""

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path


def find_adb_binary():
    """Return path to adb executable if available on Mac/Windows/Linux, else None."""
    which_adb = shutil.which("adb")
    if which_adb:
        return which_adb

    candidates = []
    if sys.platform == "darwin":
        candidates.extend([
            Path.home() / "Library/Android/sdk/platform-tools/adb",
            Path("/opt/homebrew/bin/adb"),
            Path("/usr/local/bin/adb"),
        ])
    elif sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            candidates.append(Path(local_app) / "Android/Sdk/platform-tools/adb.exe")
        if hasattr(sys, "_MEIPASS"):
            candidates.append(Path(sys._MEIPASS) / "platform-tools/adb.exe")
        candidates.append(Path("C:/platform-tools/adb.exe"))

    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def _run_adb(adb_path, args, timeout=5):
    kwargs = {"capture_output": True, "text": True, "timeout": timeout}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    return subprocess.run([adb_path, *args], **kwargs)


def start_usb_mirror_watcher(port=5005, package_name="com.nidhay.irmirror", poll_interval=3.0):
    """Start a daemon thread that sets up adb reverse and auto-launches IR Mirror on USB connect."""
    def _watch():
        launched_serials = set()
        while True:
            try:
                adb = find_adb_binary()
                if not adb:
                    time.sleep(poll_interval * 2)
                    continue

                res = _run_adb(adb, ["devices"], timeout=4)
                if res.returncode != 0:
                    time.sleep(poll_interval)
                    continue

                connected_serials = set()
                for line in res.stdout.splitlines()[1:]:
                    parts = line.strip().split()
                    if len(parts) >= 2 and parts[1] == "device":
                        connected_serials.add(parts[0])

                # Clear disconnected devices so re-plugging triggers auto-launch again
                launched_serials &= connected_serials

                for serial in connected_serials:
                    if serial not in launched_serials:
                        _run_adb(adb, ["-s", serial, "reverse", f"tcp:{port}", f"tcp:{port}"], timeout=4)
                        _run_adb(
                            adb,
                            ["-s", serial, "shell", "monkey", "-p", package_name,
                             "-c", "android.intent.category.LAUNCHER", "1"],
                            timeout=6,
                        )
                        launched_serials.add(serial)
                        print(f"[ADB-USB] Wired reverse (:{port}) + launched {package_name} on {serial}")
            except Exception as e:
                print(f"[ADB-USB] Watcher error: {e}")

            time.sleep(poll_interval)

    t = threading.Thread(target=_watch, daemon=True, name="ADB-USB-Mirror-Watcher")
    t.start()
    return t
