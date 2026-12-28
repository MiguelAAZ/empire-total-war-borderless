"""Borderless Fullscreen & Free Alt-Tab helper for Empire: Total War.

Standalone, zero-dependency Windows utility that switches Empire: Total War
to native-resolution windowed mode, strips window chrome/borders, and
automatically releases the mouse cursor when you Alt-Tab out.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import time

# ---------------------------------------------------------------------------
# Paths & constants
# ---------------------------------------------------------------------------
EMPIRE_APPID = "10500"
EMPIRE_EXE_NAME = "empire.exe"

SCRIPT_DIR = Path(__file__).resolve().parent
BACKUP_DIR = SCRIPT_DIR / "backups"
PREFS_PATH = (
    Path(os.environ.get("APPDATA", ""))
    / "The Creative Assembly"
    / "Empire"
    / "scripts"
    / "preferences.empire_script.txt"
)
PREFS_BACKUP = BACKUP_DIR / "preferences.empire_script.txt.vanilla"

# Win32 constants
GWL_STYLE = -16
GWL_EXSTYLE = -20

WS_BORDER = 0x00800000
WS_DLGFRAME = 0x00400000
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_SYSMENU = 0x00080000

CHROME_STYLE_MASK = (
    WS_CAPTION
    | WS_THICKFRAME
    | WS_MINIMIZEBOX
    | WS_MAXIMIZEBOX
    | WS_SYSMENU
    | WS_BORDER
    | WS_DLGFRAME
)

WS_EX_DLGMODALFRAME = 0x00000001
WS_EX_WINDOWEDGE = 0x00000100
WS_EX_CLIENTEDGE = 0x00000200
WS_EX_STATICEDGE = 0x00020000

CHROME_EXSTYLE_MASK = (
    WS_EX_DLGMODALFRAME | WS_EX_WINDOWEDGE | WS_EX_CLIENTEDGE | WS_EX_STATICEDGE
)

SW_RESTORE = 9
HWND_NOTOPMOST = -2
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040

MONITOR_DEFAULTTOPRIMARY = 1
MONITOR_DEFAULTTONEAREST = 2

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

HOTKEY_ID_UNLOCK_CURSOR = 1
HOTKEY_ID_REAPPLY_BORDERLESS = 2
VK_U = 0x55
VK_B = 0x42

TRACKED_PREF_KEYS = (
    "gfx_fullscreen",
    "x_res",
    "y_res",
    "x_pos",
    "y_pos",
    "fix_res",
    "fix_window_pos",
)


# ---------------------------------------------------------------------------
# Win32 setup & DPI awareness
# ---------------------------------------------------------------------------
class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


_IS_WIN32 = sys.platform == "win32"
_USER32 = ctypes.WinDLL("user32", use_last_error=True) if _IS_WIN32 else None
_KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True) if _IS_WIN32 else None


def _init_win32() -> None:
    if not _IS_WIN32 or _USER32 is None or _KERNEL32 is None:
        return

    # Per-Monitor V2 DPI awareness so physical pixels match monitor bounds.
    try:
        fn = _USER32.SetProcessDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = wintypes.BOOL
        if not fn(ctypes.c_void_p(-4)):
            _USER32.SetProcessDPIAware()
    except Exception:
        try:
            _USER32.SetProcessDPIAware()
        except Exception:
            pass

    # Explicit 64-bit safe argtypes/restypes.
    _USER32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    _USER32.SetWindowPos.restype = wintypes.BOOL

    _USER32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _USER32.GetWindowLongW.restype = wintypes.LONG

    _USER32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
    _USER32.SetWindowLongW.restype = wintypes.LONG

    _USER32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _USER32.GetWindowRect.restype = wintypes.BOOL

    _USER32.IsIconic.argtypes = [wintypes.HWND]
    _USER32.IsIconic.restype = wintypes.BOOL

    _USER32.IsZoomed.argtypes = [wintypes.HWND]
    _USER32.IsZoomed.restype = wintypes.BOOL

    _USER32.IsWindowVisible.argtypes = [wintypes.HWND]
    _USER32.IsWindowVisible.restype = wintypes.BOOL

    _USER32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _USER32.ShowWindow.restype = wintypes.BOOL

    _USER32.GetForegroundWindow.argtypes = []
    _USER32.GetForegroundWindow.restype = wintypes.HWND

    _USER32.ClipCursor.argtypes = [ctypes.POINTER(wintypes.RECT)]
    _USER32.ClipCursor.restype = wintypes.BOOL

    _USER32.MonitorFromPoint.argtypes = [_POINT, wintypes.DWORD]
    _USER32.MonitorFromPoint.restype = wintypes.HMONITOR

    _USER32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    _USER32.MonitorFromWindow.restype = wintypes.HMONITOR

    _USER32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
    _USER32.GetMonitorInfoW.restype = wintypes.BOOL

    _USER32.GetSystemMetrics.argtypes = [ctypes.c_int]
    _USER32.GetSystemMetrics.restype = ctypes.c_int

    _USER32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _USER32.GetWindowThreadProcessId.restype = wintypes.DWORD

    _KERNEL32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _KERNEL32.OpenProcess.restype = wintypes.HANDLE

    _KERNEL32.CloseHandle.argtypes = [wintypes.HANDLE]
    _KERNEL32.CloseHandle.restype = wintypes.BOOL

    _KERNEL32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _KERNEL32.QueryFullProcessImageNameW.restype = wintypes.BOOL


_init_win32()


# ---------------------------------------------------------------------------
# Preferences helpers (encoding- & BOM-preserving)
# ---------------------------------------------------------------------------
def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def _detect_encoding(raw: bytes) -> tuple[str, bytes]:
    if raw.startswith(b"\xff\xfe"):
        return "utf-16-le", b"\xff\xfe"
    if raw.startswith(b"\xfe\xff"):
        return "utf-16-be", b"\xfe\xff"
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8", b"\xef\xbb\xbf"
    try:
        raw.decode("utf-8")
        return "utf-8", b""
    except UnicodeDecodeError:
        return "latin-1", b""


def _read_prefs_text(path: Path) -> tuple[str, str, bytes, str]:
    raw = path.read_bytes()
    enc, bom = _detect_encoding(raw)
    body = raw[len(bom) :]
    text = body.decode(enc)
    newline = "\r\n" if "\r\n" in text else "\n"
    return text, enc, bom, newline


def _write_prefs_text(path: Path, text: str, enc: str, bom: bytes) -> None:
    payload = bom + text.encode(enc)
    path.write_bytes(payload)


def get_primary_resolution() -> tuple[int, int]:
    if not _IS_WIN32 or _USER32 is None:
        return (1920, 1080)
    w = int(_USER32.GetSystemMetrics(0))
    h = int(_USER32.GetSystemMetrics(1))
    if w <= 0 or h <= 0:
        return (1920, 1080)
    return (w, h)


def _read_pref_values(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for key in TRACKED_PREF_KEYS:
        m = re.search(rf"^[ \t]*{re.escape(key)}[ \t]+([^;]+);", text, flags=re.MULTILINE)
        values[key] = m.group(1).strip() if m else "<missing>"
    return values


def _set_pref_key(text: str, key: str, value: str, newline: str) -> tuple[str, bool]:
    pattern = re.compile(rf"^([ \t]*{re.escape(key)}[ \t]+)([^;]+)(;.*)$", flags=re.MULTILINE)
    if pattern.search(text):
        new_text = pattern.sub(rf"\g<1>{value}\g<3>", text, count=1)
        return new_text, new_text != text
    suffix = "" if text.endswith(newline) or text == "" else newline
    return f"{text}{suffix}{key} {value};{newline}", True


def setup_prefs(target_w: int | None = None, target_h: int | None = None) -> int:
    if not PREFS_PATH.exists():
        print(f"ERROR: Empire preferences file not found: {PREFS_PATH}", file=sys.stderr)
        return 1

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if not PREFS_BACKUP.exists():
        shutil.copy2(PREFS_PATH, PREFS_BACKUP)
        print(f"Created pristine backup: {PREFS_BACKUP} (SHA256={sha256(PREFS_BACKUP)})")
    else:
        print(f"Using existing backup  : {PREFS_BACKUP} (SHA256={sha256(PREFS_BACKUP)})")

    if target_w is None or target_h is None:
        target_w, target_h = get_primary_resolution()

    text, enc, bom, newline = _read_prefs_text(PREFS_PATH)
    updates = {
        "gfx_fullscreen": "false",
        "x_res": str(target_w),
        "y_res": str(target_h),
        "x_pos": "0",
        "y_pos": "0",
        "fix_res": "false",
        "fix_window_pos": "false",
    }

    changed_keys: list[str] = []
    for k, v in updates.items():
        text, changed = _set_pref_key(text, k, v, newline)
        if changed:
            changed_keys.append(f"{k}={v}")

    _write_prefs_text(PREFS_PATH, text, enc, bom)
    nl_label = "CRLF" if newline == "\r\n" else "LF"
    bom_label = bom.hex().upper() if bom else "none"
    print(f"Updated {PREFS_PATH} (encoding={enc}, BOM={bom_label}, newline={nl_label})")
    print(f"  Changed: {', '.join(changed_keys) if changed_keys else 'none (already configured)'}")
    return 0


def restore_prefs() -> int:
    if not PREFS_BACKUP.exists():
        print(f"ERROR: No backup found at {PREFS_BACKUP}", file=sys.stderr)
        return 1

    shutil.copy2(PREFS_BACKUP, PREFS_PATH)
    b_hash = sha256(PREFS_BACKUP)
    p_hash = sha256(PREFS_PATH)
    print(f"Restored {PREFS_PATH} from backup.")
    print(f"  BACKUP SHA256: {b_hash}")
    print(f"  PREFS  SHA256: {p_hash}")
    print(f"  MATCH        : {b_hash == p_hash}")
    return 0 if b_hash == p_hash else 1


# ---------------------------------------------------------------------------
# Win32 window & cursor helpers
# ---------------------------------------------------------------------------
def _process_image_name(pid: int) -> str:
    if not pid or not _IS_WIN32 or _KERNEL32 is None:
        return ""
    handle = _KERNEL32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(len(buf))
        if _KERNEL32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value.rsplit("\\", 1)[-1].lower()
    except Exception:
        pass
    finally:
        _KERNEL32.CloseHandle(handle)
    return ""


def _get_target_monitor_rect(hwnd: int | None, target_primary: bool = True) -> wintypes.RECT | None:
    if not _IS_WIN32 or _USER32 is None:
        return None
    if target_primary or not hwnd:
        hmon = _USER32.MonitorFromPoint(_POINT(0, 0), MONITOR_DEFAULTTOPRIMARY)
    else:
        hmon = _USER32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not hmon:
        return None
    mi = _MONITORINFO()
    mi.cbSize = ctypes.sizeof(_MONITORINFO)
    if not _USER32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
        return None
    return mi.rcMonitor


def find_empire_hwnd() -> int:
    """Return the main visible HWND owned by Empire.exe, or 0 if not running."""
    if not _IS_WIN32 or _USER32 is None:
        return 0
    own_pid = os.getpid()
    matches: list[tuple[int, int]] = []
    enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _enum(hwnd: int, _lparam: int) -> bool:
        if not _USER32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        _USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) == own_pid:
            return True
        if _process_image_name(int(pid.value)) != EMPIRE_EXE_NAME:
            return True
        rect = wintypes.RECT()
        if not _USER32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return True
        w = rect.right - rect.left
        h = rect.bottom - rect.top
        # Skip tiny splash/helper windows.
        if w < 320 or h < 200:
            return True
        matches.append((w * h, int(hwnd)))
        return True

    _USER32.EnumWindows(enum_proc_type(_enum), 0)
    if not matches:
        return 0
    matches.sort(key=lambda item: item[0], reverse=True)
    return matches[0][1]


def needs_borderless(hwnd: int, target_primary: bool = True) -> bool:
    """True when Empire's window still has borders/chrome or wrong monitor bounds."""
    if not hwnd or not _IS_WIN32 or _USER32 is None:
        return False
    if _USER32.IsIconic(hwnd):
        return False
    style = int(_USER32.GetWindowLongW(hwnd, GWL_STYLE))
    ex_style = int(_USER32.GetWindowLongW(hwnd, GWL_EXSTYLE))
    if (style & CHROME_STYLE_MASK) != 0 or (ex_style & CHROME_EXSTYLE_MASK) != 0:
        return True
    rc = _get_target_monitor_rect(hwnd, target_primary=target_primary)
    if rc is None:
        return False
    wr = wintypes.RECT()
    if not _USER32.GetWindowRect(hwnd, ctypes.byref(wr)):
        return False
    return (
        wr.left != rc.left
        or wr.top != rc.top
        or wr.right != rc.right
        or wr.bottom != rc.bottom
    )


def apply_borderless_empire(hwnd: int | None = None, target_primary: bool = True) -> tuple[bool, str]:
    """Strip chrome/borders from Empire.exe and size it cleanly to full monitor bounds."""
    if not _IS_WIN32 or _USER32 is None:
        return False, "Borderless helper is Windows-only."
    target = hwnd or find_empire_hwnd()
    if not target:
        return False, "Empire.exe window not found."
    try:
        if _USER32.IsIconic(target) or _USER32.IsZoomed(target):
            _USER32.ShowWindow(target, SW_RESTORE)

        ctypes.set_last_error(0)
        style = int(_USER32.GetWindowLongW(target, GWL_STYLE))
        _USER32.SetWindowLongW(target, GWL_STYLE, style & ~CHROME_STYLE_MASK)
        err_style = ctypes.get_last_error()
        if err_style == 5:
            return False, "ERROR_ACCESS_DENIED (5): Empire.exe is running as Administrator. Run Launch_Empire_Borderless.bat as Administrator."

        ctypes.set_last_error(0)
        ex_style = int(_USER32.GetWindowLongW(target, GWL_EXSTYLE))
        _USER32.SetWindowLongW(target, GWL_EXSTYLE, ex_style & ~CHROME_EXSTYLE_MASK)
        err_ex = ctypes.get_last_error()
        if err_ex == 5:
            return False, "ERROR_ACCESS_DENIED (5): Empire.exe is running as Administrator. Run Launch_Empire_Borderless.bat as Administrator."

        rc = _get_target_monitor_rect(target, target_primary=target_primary)
        if rc is None:
            return False, "Could not query target monitor dimensions."

        w = rc.right - rc.left
        h = rc.bottom - rc.top
        ctypes.set_last_error(0)
        ok = _USER32.SetWindowPos(
            target,
            HWND_NOTOPMOST,
            rc.left,
            rc.top,
            w,
            h,
            SWP_FRAMECHANGED | SWP_SHOWWINDOW,
        )
        if not ok:
            err_pos = ctypes.get_last_error()
            if err_pos == 5:
                return False, "ERROR_ACCESS_DENIED (5): Empire.exe is running as Administrator. Run Launch_Empire_Borderless.bat as Administrator."
            return False, f"SetWindowPos failed (Win32 error {err_pos})."
        if needs_borderless(target, target_primary=target_primary):
            return False, f"SetWindowPos succeeded but window still reports borders/wrong rect (target {w}x{h} at {rc.left},{rc.top})."
        return True, f"Borderless applied ({w}x{h} at {rc.left},{rc.top})."
    except Exception as exc:
        return False, f"Borderless failed: {exc}"


def release_cursor() -> bool:
    """Release any Win32 cursor clip so the mouse can move freely across monitors."""
    if not _IS_WIN32 or _USER32 is None:
        return False
    return bool(_USER32.ClipCursor(None))


# ---------------------------------------------------------------------------
# Global hotkey listener thread
# ---------------------------------------------------------------------------
class _HotkeyThread(threading.Thread):
    def __init__(self, on_unlock: callable, on_reapply: callable) -> None:
        super().__init__(daemon=True)
        self._on_unlock = on_unlock
        self._on_reapply = on_reapply
        self._thread_id: int = 0
        self._ready = threading.Event()

    def stop(self) -> None:
        if self._thread_id and _USER32 is not None:
            _USER32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self.join(timeout=2.0)

    def run(self) -> None:
        if not _IS_WIN32 or _USER32 is None or _KERNEL32 is None:
            self._ready.set()
            return
        self._thread_id = int(_KERNEL32.GetCurrentThreadId())
        mods = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT
        u_ok = bool(_USER32.RegisterHotKey(None, HOTKEY_ID_UNLOCK_CURSOR, mods, VK_U))
        b_ok = bool(_USER32.RegisterHotKey(None, HOTKEY_ID_REAPPLY_BORDERLESS, mods, VK_B))
        print(
            f"[hotkeys] Ctrl+Shift+U (unlock cursor)={'OK' if u_ok else 'FAILED'} | "
            f"Ctrl+Shift+B (re-apply borderless)={'OK' if b_ok else 'FAILED'}"
        )
        self._ready.set()

        msg = wintypes.MSG()
        try:
            while _USER32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    hk_id = int(msg.wParam)
                    if hk_id == HOTKEY_ID_UNLOCK_CURSOR:
                        self._on_unlock()
                    elif hk_id == HOTKEY_ID_REAPPLY_BORDERLESS:
                        self._on_reapply()
        finally:
            if u_ok:
                _USER32.UnregisterHotKey(None, HOTKEY_ID_UNLOCK_CURSOR)
            if b_ok:
                _USER32.UnregisterHotKey(None, HOTKEY_ID_REAPPLY_BORDERLESS)


# ---------------------------------------------------------------------------
# Watch & CLI modes
# ---------------------------------------------------------------------------
def cmd_status() -> int:
    w, h = get_primary_resolution()
    print("=== Empire: Total War Borderless Helper Status ===")
    print(f"Primary monitor     : {w}x{h}")
    print(f"Preferences file    : {PREFS_PATH.exists()} ({PREFS_PATH})")
    if PREFS_PATH.exists():
        text, enc, bom, newline = _read_prefs_text(PREFS_PATH)
        vals = _read_pref_values(text)
        nl_label = "CRLF" if newline == "\r\n" else "LF"
        bom_label = bom.hex().upper() if bom else "none"
        print(f"  Encoding / NL     : {enc} (BOM={bom_label}, {nl_label})")
        for k in TRACKED_PREF_KEYS:
            print(f"  {k:<16}  : {vals[k]}")
    print(f"Vanilla backup      : {PREFS_BACKUP.exists()} ({PREFS_BACKUP})")
    if PREFS_BACKUP.exists():
        print(f"  Backup SHA256     : {sha256(PREFS_BACKUP)}")
        if PREFS_PATH.exists():
            print(f"  Matches vanilla   : {sha256(PREFS_PATH) == sha256(PREFS_BACKUP)}")
    hwnd = find_empire_hwnd()
    if hwnd:
        print(f"Empire.exe running  : True (HWND=0x{hwnd:X}, needs_borderless={needs_borderless(hwnd)})")
    else:
        print("Empire.exe running  : False")
    return 0


def cmd_once() -> int:
    ok, msg = apply_borderless_empire(target_primary=True)
    print(msg)
    return 0 if ok else 1


def cmd_watch(exit_with_game: bool = False) -> int:
    def _on_unlock() -> None:
        ok = release_cursor()
        print(f"[hotkey] Cursor released (ClipCursor(None) -> {ok}).")

    def _on_reapply() -> None:
        ok, msg = apply_borderless_empire(target_primary=True)
        print(f"[hotkey] {msg} (ok={ok})")

    hk = _HotkeyThread(_on_unlock, _on_reapply)
    hk.start()
    hk._ready.wait(timeout=2.0)

    print("[watch] Monitoring Empire.exe (Ctrl+C to stop)...")
    if exit_with_game:
        print("[watch] Will exit automatically after Empire.exe closes.")

    started_at = time.monotonic()
    seen_game = False
    missing_since: float | None = None
    last_applied_hwnd = 0
    last_unclip_hwnd = 0

    try:
        while True:
            hwnd = find_empire_hwnd()
            if hwnd:
                seen_game = True
                missing_since = None

                if needs_borderless(hwnd, target_primary=True):
                    ok, msg = apply_borderless_empire(hwnd, target_primary=True)
                    if hwnd != last_applied_hwnd or not ok:
                        print(f"[watch] HWND=0x{hwnd:X}: {msg}")
                    else:
                        print(f"[watch] Re-applied after mode/window change: {msg}")
                    last_applied_hwnd = hwnd

                fg = int(_USER32.GetForegroundWindow() or 0) if _USER32 is not None else 0
                if fg != hwnd:
                    release_cursor()
                    if last_unclip_hwnd != hwnd:
                        last_unclip_hwnd = hwnd
                else:
                    last_unclip_hwnd = 0
            else:
                if exit_with_game:
                    now = time.monotonic()
                    if seen_game:
                        if missing_since is None:
                            missing_since = now
                        elif now - missing_since >= 3.0:
                            print("[watch] Empire.exe closed. Exiting.")
                            break
                    elif now - started_at >= 180.0:
                        print("[watch] Timed out waiting for Empire.exe (180s). Exiting.")
                        break

            time.sleep(0.4)
    except KeyboardInterrupt:
        print("\n[watch] Stopped by user.")
    finally:
        hk.stop()
        release_cursor()
    return 0


def cmd_launch() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(line_buffering=True)
        except Exception:
            pass
    existing = find_empire_hwnd()
    if existing:
        print(f"[launch] Empire.exe is already running (HWND=0x{existing:X}); skipping Steam launch.", flush=True)
        return cmd_watch(exit_with_game=True)
    rc = setup_prefs()
    if rc != 0:
        return rc
    if not _IS_WIN32:
        print("ERROR: --launch is Windows-only.", file=sys.stderr, flush=True)
        return 1
    uri = f"steam://rungameid/{EMPIRE_APPID}"
    print(f"[launch] Starting Empire: Total War via {uri}...", flush=True)
    os.startfile(uri)  # noqa: S606 - trusted Steam game URI
    return cmd_watch(exit_with_game=True)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(line_buffering=True)
        except Exception:
            pass
    parser = argparse.ArgumentParser(
        description="Borderless Fullscreen & Free Alt-Tab helper for Empire: Total War."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--setup-prefs", action="store_true", help="Backup and switch Empire to windowed native resolution.")
    group.add_argument("--restore-prefs", action="store_true", help="Restore vanilla preferences.empire_script.txt from backup.")
    group.add_argument("--once", action="store_true", help="Apply borderless fullscreen once to running Empire.exe.")
    group.add_argument("--watch", action="store_true", help="Continuously enforce borderless fullscreen and auto-release cursor on Alt-Tab.")
    group.add_argument("--launch", action="store_true", help="Configure prefs, launch Empire via Steam, and watch until exit.")
    group.add_argument("--status", action="store_true", help="Show monitor, preferences, backup, and Empire.exe window status.")
    parser.add_argument("--exit-with-game", action="store_true", help="With --watch, exit cleanly 3s after Empire.exe closes.")
    args = parser.parse_args()

    if args.setup_prefs:
        return setup_prefs()
    if args.restore_prefs:
        return restore_prefs()
    if args.once:
        return cmd_once()
    if args.watch:
        return cmd_watch(exit_with_game=args.exit_with_game)
    if args.launch:
        return cmd_launch()
    return cmd_status()


if __name__ == "__main__":
    raise SystemExit(main())
