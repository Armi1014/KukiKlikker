import os


def set_window_geometry_centered(root, width, height, min_width=640, min_height=480):
    """Apply centered geometry with safe minimum size."""
    target_w = int(max(min_width, width))
    target_h = int(max(min_height, height))
    try:
        root.update_idletasks()
        screen_w = int(root.winfo_screenwidth())
        screen_h = int(root.winfo_screenheight())
    except Exception:
        screen_w = target_w
        screen_h = target_h

    pos_x = max(0, (screen_w - target_w) // 2)
    pos_y = max(0, (screen_h - target_h) // 2)
    try:
        root.geometry(f"{target_w}x{target_h}+{pos_x}+{pos_y}")
    except Exception:
        root.geometry(f"{target_w}x{target_h}")


def _vertical_work_area(root, fallback_height=900):
    try:
        if os.name == "nt":
            import ctypes

            class _Rect(ctypes.Structure):
                _fields_ = [
                    ("left", ctypes.c_long),
                    ("top", ctypes.c_long),
                    ("right", ctypes.c_long),
                    ("bottom", ctypes.c_long),
                ]

            rect = _Rect()
            if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
                return int(rect.top), int(rect.bottom)
    except Exception:
        pass

    try:
        top = int(root.winfo_vrooty())
        height = int(root.winfo_vrootheight())
        if height > 0:
            return top, top + height
    except Exception:
        pass

    try:
        return 0, int(root.winfo_screenheight())
    except Exception:
        return 0, int(fallback_height)


def recenter_window_y_only(root, fallback_height=900):
    """Keep current X while centering vertically in desktop work area."""
    try:
        root.update_idletasks()
        current_x = int(root.winfo_x())
        current_w = max(1, int(root.winfo_width()))
        current_h = max(1, int(root.winfo_height()))
        area_top, area_bottom = _vertical_work_area(root, fallback_height=fallback_height)
        area_h = max(current_h, int(area_bottom - area_top))
        centered_y = int(area_top + max(0, (area_h - current_h) // 2))
        root.geometry(f"{current_w}x{current_h}+{current_x}+{centered_y}")
    except Exception:
        pass
