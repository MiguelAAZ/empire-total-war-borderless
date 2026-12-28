# Empire: Total War — Borderless Fullscreen & Free Alt-Tab

A lightweight, zero-dependency Windows launcher that runs **Empire: Total War** (Steam) in **true borderless fullscreen** at your primary monitor's native resolution—with instant Alt-Tab and automatic multi-monitor mouse cursor release.

No DLL injection, no game file changes, and `Empire.exe` is never modified.

## Features

- **True borderless fullscreen:** switches the game to windowed mode at your primary monitor's exact physical resolution (Per-Monitor V2 DPI aware) and strips the title bar, borders, and maximized offsets so the HUD is never clipped.
- **Instant Alt-Tab & multi-monitor freedom:** no more minimize/black-screen delays or Direct3D 9 context resets when switching windows.
- **Automatic cursor release:** calls `ClipCursor(None)` whenever the game loses focus, so the mouse never stays trapped.
- **Automatic mode re-enforcement:** watches the game window and re-applies borderless automatically after menu/campaign/battle transitions.
- **Safe, reversible backups:** preserves the original `preferences.empire_script.txt` (including its `UTF-16 LE` BOM and `CRLF` line endings) in a local `backups/` folder and can restore it byte-for-byte.
- **Zero external dependencies:** uses only the Python standard library and Win32 `ctypes`.

## Requirements

- Windows 10 or Windows 11
- Python 3.10+ (standard library only)
- **Empire: Total War** on Steam

## Quick Start

1. Download or clone this repository anywhere you like.
2. Double-click **`Launch_Empire_Borderless.bat`**.
   - On first run, it backs up your original `preferences.empire_script.txt` into `backups/` and configures windowed mode at your primary monitor's resolution.
   - It launches Empire via Steam (`steam://rungameid/10500`)—or attaches immediately if `Empire.exe` is already running—and keeps monitoring the window until 3 seconds after you close the game.

## Global Hotkeys

While the launcher/watcher is running:

| Hotkey | Action |
|---|---|
| `Ctrl+Shift+U` | Immediately release the mouse cursor (`ClipCursor(None)`) |
| `Ctrl+Shift+B` | Force re-apply borderless fullscreen to `Empire.exe` |

## CLI Commands

You can also run `borderless_etw.py` directly from PowerShell or Command Prompt:

```powershell
# Configure prefs, launch via Steam (or attach if open), and watch until exit
py borderless_etw.py --launch

# Watch an already running or manually launched game
py borderless_etw.py --watch

# Apply borderless once to the currently running Empire.exe window
py borderless_etw.py --once

# Back up and update preferences.empire_script.txt without launching
py borderless_etw.py --setup-prefs

# Restore your original preferences.empire_script.txt byte-for-byte
py borderless_etw.py --restore-prefs

# Inspect monitor bounds, current preferences, backup status, and running window
py borderless_etw.py --status
```

## How It Works

1. Backs up `%APPDATA%\The Creative Assembly\Empire\scripts\preferences.empire_script.txt` to `.\backups\preferences.empire_script.txt.vanilla` (only if no backup already exists).
2. Updates `gfx_fullscreen false`, `x_res`/`y_res` to your primary monitor's physical resolution, `x_pos 0`, `y_pos 0`, `fix_res false`, and `fix_window_pos false`, preserving the file's original `UTF-16 LE` BOM and `CRLF` endings.
3. Uses Win32 `SetWindowLongW` / `SetWindowPos` to strip window chrome (`WS_CAPTION`, `WS_THICKFRAME`, borders, etc.) and fit the window cleanly to the primary monitor rectangle.
4. Calls `ClipCursor(None)` automatically whenever `Empire.exe` is not the foreground window.

## Troubleshooting

- **`ERROR_ACCESS_DENIED (5)`:** `Empire.exe` (or Steam) is running as Administrator. Either run Steam/Empire normally or right-click `Launch_Empire_Borderless.bat` and choose **Run as administrator**.
- **White title bar appears after switching resolution in-game:** press `Ctrl+Shift+B` (or let `--watch` detect and re-apply it automatically).
- **Revert everything:** close the game, run `py borderless_etw.py --restore-prefs`, and delete this folder.

## Credits

Built in collaboration with **Google Antigravity**.

## License

Released under the [MIT License](LICENSE).

## Disclaimer

Unofficial fan utility. Not affiliated with or endorsed by Creative Assembly or SEGA. *Empire: Total War* and *Total War* are trademarks of their respective owners.
