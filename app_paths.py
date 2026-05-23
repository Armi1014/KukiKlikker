import os
import shutil
import sys


def resolve_resource_dir():
    """Return bundled resources directory for source and frozen builds."""
    if getattr(sys, "frozen", False):
        return str(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)))
    return os.path.dirname(os.path.abspath(__file__))


def resolve_user_data_dir(app_name="KukiKlikker"):
    """Return writable per-user app data directory."""
    if os.name == "nt":
        base_dir = os.getenv("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    elif sys.platform == "darwin":
        base_dir = os.path.expanduser("~/Library/Application Support")
    else:
        base_dir = os.getenv("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")

    data_dir = os.path.join(base_dir, str(app_name).strip() or "KukiKlikker")
    os.makedirs(data_dir, exist_ok=True)
    return data_dir


def migrate_legacy_save_file_if_needed(save_file, legacy_save_file):
    """Copy save from old location into new user-data dir on first run."""
    try:
        if os.path.abspath(save_file) == os.path.abspath(legacy_save_file):
            return False
        if os.path.exists(save_file):
            return False
        if not os.path.exists(legacy_save_file):
            return False
        os.makedirs(os.path.dirname(save_file), exist_ok=True)
        shutil.copy2(legacy_save_file, save_file)
        return True
    except Exception:
        return False
