"""
System tools Veda can use. A brain reads each function's name, type hints and docstring to decide
when to call it, and each returns a short string that the brain reads back to the user.

To add a new ability: write a function below with type hints and a docstring, then add it to ALL_TOOLS.
"""

import datetime
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

HOME = Path.home()


# ----------------------------------------------------------------------------
# Hooks: the app plugs in how to ask the user yes/no and where to show tool activity
# ----------------------------------------------------------------------------

class _Hooks:
    confirm = staticmethod(lambda question: False)  # replaced by the app
    log = staticmethod(print)


_hooks = _Hooks()


def set_hooks(confirm=None, log=None):
    if confirm:
        _hooks.confirm = confirm
    if log:
        _hooks.log = log


def init_com():
    """Windows audio control needs COM initialised in every thread that uses it."""
    if sys.platform == "win32":
        try:
            import comtypes

            comtypes.CoInitialize()
        except Exception:
            pass


# ----------------------------------------------------------------------------
# Folders Veda is allowed to touch
# ----------------------------------------------------------------------------

def _windows_folder(registry_name: str, fallback: Path) -> Path:
    """Find the real location of Desktop/Downloads/etc. (Windows may have moved them into OneDrive)."""
    if sys.platform != "win32":
        return fallback
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            value, _ = winreg.QueryValueEx(key, registry_name)
        p = Path(os.path.expandvars(value))
        if p.exists():
            return p
    except Exception:
        pass
    return fallback


DOWNLOADS = _windows_folder("{374DE290-123F-4565-9164-ABA4F2F8CF03}", HOME / "Downloads")
DESKTOP = _windows_folder("Desktop", HOME / "Desktop")
DOCUMENTS = _windows_folder("Personal", HOME / "Documents")
PICTURES = _windows_folder("My Pictures", HOME / "Pictures")
ALLOWED_ROOTS = [DOWNLOADS, DESKTOP, DOCUMENTS, PICTURES]
UNDO_LOG = HOME / ".veda_undo.json"

FILE_TYPES = {
    "Images": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg"],
    "Documents": [".pdf", ".doc", ".docx", ".txt", ".ppt", ".pptx", ".xls", ".xlsx", ".csv"],
    "Videos": [".mp4", ".mkv", ".avi", ".mov"],
    "Audio": [".mp3", ".wav", ".m4a", ".flac"],
    "Code": [".py", ".js", ".html", ".css", ".cpp", ".c", ".java", ".ino", ".ipynb"],
    "Archives": [".zip", ".rar", ".7z", ".tar", ".gz"],
    "Installers": [".exe", ".msi"],
}

APPS = {
    "chrome": "chrome",
    "edge": "msedge",
    "firefox": "firefox",
    "vscode": "code",
    "vs code": "code",
    "notepad": "notepad",
    "calculator": "calc",
    "paint": "mspaint",
    "command prompt": "cmd",
    "terminal": "wt",
    "task manager": "taskmgr",
    "settings": "ms-settings:",
    "file explorer": "explorer",
}


def resolve_allowed(path_or_name: str) -> Path:
    """Map 'downloads' / 'Desktop' / a full path to a folder, only if it's inside ALLOWED_ROOTS."""
    key = path_or_name.strip().lower()
    for root in ALLOWED_ROOTS:
        if key == root.name.lower():
            return root
    p = Path(path_or_name).expanduser().resolve()
    for root in ALLOWED_ROOTS:
        try:
            p.relative_to(root.resolve())
            return p
        except ValueError:
            continue
    raise PermissionError(f"I'm only allowed to work in: {', '.join(r.name for r in ALLOWED_ROOTS)}")


# ----------------------------------------------------------------------------
# The tools
# ----------------------------------------------------------------------------

def open_this_pc() -> str:
    """Open 'This PC' (File Explorer's computer view)."""
    if sys.platform != "win32":
        return "Opening This PC is only supported on Windows."
    os.startfile("::{20D04FE0-3AEA-1069-A2D8-08002B30309D}")
    return "Opened This PC."


def open_folder(name: str) -> str:
    """Open one of the user's folders in File Explorer.

    Args:
        name: One of downloads, desktop, documents, pictures.
    """
    try:
        path = resolve_allowed(name)
    except PermissionError as e:
        return str(e)
    if sys.platform == "win32":
        os.startfile(str(path))
    else:
        subprocess.Popen(["xdg-open", str(path)])
    return f"Opened {path.name}."


def open_app(name: str) -> str:
    """Open an application by name, for example chrome, vscode, notepad, calculator, settings.
    For the downloads, desktop, documents or pictures folders use open_folder instead.

    Args:
        name: The app to open.
    """
    target = APPS.get(name.strip().lower())
    if target is None:
        if not re.fullmatch(r"[\w .\-]{1,40}", name):
            return "That doesn't look like a valid app name."
        target = name.strip()
    if sys.platform == "win32":
        subprocess.Popen(f'start "" "{target}"', shell=True)
    else:
        subprocess.Popen([target])
    return f"Opening {name}."


def close_app(name: str) -> str:
    """Close a running application by name. Asks the user to confirm first.

    Args:
        name: The app to close, for example chrome or notepad.
    """
    import psutil

    matches = [p for p in psutil.process_iter(["name"])
               if name.lower().replace(" ", "") in (p.info["name"] or "").lower().replace(" ", "")]
    if not matches:
        return f"I couldn't find {name} running."
    if not _hooks.confirm(f"Close {name}? Unsaved work in it may be lost."):
        return "Okay, I left it open."
    for p in matches:
        try:
            p.terminate()
        except Exception:
            pass
    return f"Closed {name}."


def open_website(url: str) -> str:
    """Open a website in the default browser.

    Args:
        url: The website address, for example youtube.com.
    """
    if not url.startswith("http"):
        url = "https://" + url
    webbrowser.open(url)
    return f"Opened {url}."


def _plan_moves(folder: Path):
    moves = []
    for f in folder.iterdir():
        if not f.is_file():
            continue
        for category, exts in FILE_TYPES.items():
            if f.suffix.lower() in exts:
                dest = folder / category / f.name
                if dest.exists():  # never overwrite
                    dest = folder / category / f"{f.stem}_{int(time.time())}{f.suffix}"
                moves.append((f, dest))
                break
    return moves


def organize_folder(folder: str) -> str:
    """Sort the files in a folder into category subfolders (Images, Documents, Videos, Code...).
    Only works on downloads, desktop, documents or pictures. Asks the user to confirm first.

    Args:
        folder: One of downloads, desktop, documents, pictures.
    """
    try:
        path = resolve_allowed(folder)
    except PermissionError as e:
        return str(e)
    if not path.is_dir():
        return f"I couldn't find the folder {folder}."
    moves = _plan_moves(path)
    if not moves:
        return "Nothing to organise there. It's already tidy."
    if not _hooks.confirm(f"I found {len(moves)} files to sort in {path.name}. Should I go ahead?"):
        return "Okay, I didn't move anything."
    done = []
    for src, dst in moves:
        dst.parent.mkdir(exist_ok=True)
        shutil.move(str(src), str(dst))
        done.append([str(src), str(dst)])
    UNDO_LOG.write_text(json.dumps(done))
    return f"Done. I sorted {len(done)} files in {path.name}. Say 'undo' if you want them back."


def undo_last_organize() -> str:
    """Undo the most recent folder organising and put the files back where they were."""
    if not UNDO_LOG.exists():
        return "There's nothing to undo."
    done = json.loads(UNDO_LOG.read_text())
    restored = 0
    for src, dst in reversed(done):
        if Path(dst).exists() and not Path(src).exists():
            shutil.move(dst, src)
            restored += 1
    UNDO_LOG.unlink()
    return f"Restored {restored} files to where they were."


def find_file(query: str) -> str:
    """Search the user's Downloads, Desktop, Documents and Pictures folders for files by name.

    Args:
        query: Part of the file name to look for.
    """
    q = query.lower()
    hits = []
    for root in ALLOWED_ROOTS:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if q in p.name.lower():
                hits.append(p)
                if len(hits) >= 5:
                    break
        if len(hits) >= 5:
            break
    if not hits:
        return f"I couldn't find anything matching {query}."
    return "Found: " + "; ".join(f"{h.name} in {h.parent.name}" for h in hits)


def open_file(query: str) -> str:
    """Open the first file whose name matches the query.

    Args:
        query: Part of the file name to open.
    """
    q = query.lower()
    for root in ALLOWED_ROOTS:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if p.is_file() and q in p.name.lower():
                if sys.platform == "win32":
                    os.startfile(str(p))
                else:
                    subprocess.Popen(["xdg-open", str(p)])
                return f"Opening {p.name}."
    return f"I couldn't find a file matching {query}."


def _volume_interface():
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    speakers = AudioUtilities.GetSpeakers()
    if hasattr(speakers, "EndpointVolume"):  # newer pycaw
        return speakers.EndpointVolume
    interface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(interface, POINTER(IAudioEndpointVolume))


def set_volume(level: int) -> str:
    """Set the system volume.

    Args:
        level: Volume from 0 to 100.
    """
    if sys.platform != "win32":
        return "Volume control is only set up for Windows."
    try:
        level = max(0, min(100, int(level)))
        _volume_interface().SetMasterVolumeLevelScalar(level / 100, None)
        return f"Volume set to {level} percent."
    except Exception as e:
        return f"I couldn't change the volume: {e}"


def mute_volume(mute: bool) -> str:
    """Mute or unmute the system sound.

    Args:
        mute: True to mute, False to unmute.
    """
    if sys.platform != "win32":
        return "Volume control is only set up for Windows."
    try:
        _volume_interface().SetMute(1 if mute else 0, None)
        return "Muted." if mute else "Unmuted."
    except Exception as e:
        return f"I couldn't change the volume: {e}"


def screenshot() -> str:
    """Take a screenshot of the screen and save it in the Pictures folder."""
    import pyautogui

    folder = PICTURES / "Screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"veda_{datetime.datetime.now():%Y%m%d_%H%M%S}.png"
    pyautogui.screenshot(str(path))
    return "Screenshot saved in your Pictures Screenshots folder."


def power_action(action: str) -> str:
    """Lock, shut down or restart the computer. Asks the user to confirm first.

    Args:
        action: One of lock, shutdown, restart.
    """
    action = action.lower()
    if action not in ("lock", "shutdown", "restart"):
        return "I can lock, shut down, or restart."
    if not _hooks.confirm(f"Do you really want me to {action} the computer?"):
        return "Okay, cancelled."
    if sys.platform != "win32":
        return "Power actions are only set up for Windows."
    if action == "lock":
        subprocess.Popen("rundll32.exe user32.dll,LockWorkStation", shell=True)
    elif action == "shutdown":
        subprocess.Popen("shutdown /s /t 30", shell=True)
        return "Shutting down in 30 seconds. Run 'shutdown /a' to abort."
    else:
        subprocess.Popen("shutdown /r /t 30", shell=True)
        return "Restarting in 30 seconds. Run 'shutdown /a' to abort."
    return "Locked."


def get_time() -> str:
    """Get the current local date and time."""
    return datetime.datetime.now().strftime("It is %I:%M %p on %A, %d %B %Y.")


def web_search(query: str) -> str:
    """Search the internet. Use this for current events, news, weather, or anything you don't reliably know.

    Args:
        query: What to search for.
    """
    try:
        try:
            from ddgs import DDGS
        except ImportError:
            from duckduckgo_search import DDGS
        results = list(DDGS().text(query, max_results=5))
    except Exception as e:
        return f"Search failed (are you online?): {e}"
    if not results:
        return "No results found."
    return "\n".join(f"- {r.get('title')}: {r.get('body')}" for r in results)


def _tool(fn):
    """Wrap a tool so each call is logged and any error goes back to the brain instead of crashing Veda."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        _hooks.log(f"{fn.__name__} {kwargs or args}")
        try:
            return str(fn(*args, **kwargs))
        except Exception as e:
            return f"{fn.__name__} failed: {e}"
    return wrapper


ALL_TOOLS = [_tool(f) for f in (
    open_this_pc, open_folder, open_app, close_app, open_website, organize_folder, undo_last_organize,
    find_file, open_file, set_volume, mute_volume, screenshot, power_action, get_time, web_search,
)]
