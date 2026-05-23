import json
import os
import re
from dataclasses import dataclass
from typing import Any


@dataclass
class BuildInfo:
    version: str = "0.0.0"
    build: str = "local"
    channel: str = "local"
    released_at: str = "unknown"
    notes_source: str = "CHANGELOG.md"


def _sanitize_text(value: Any, default: str) -> str:
    text = str(value).strip() if value is not None else ""
    return text or default


def load_build_info(resource_dir: str) -> BuildInfo:
    default = BuildInfo()
    try:
        info_path = os.path.join(resource_dir, "build_info.json")
        if not os.path.exists(info_path):
            return default
        with open(info_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            return default
        return BuildInfo(
            version=_sanitize_text(payload.get("version"), default.version),
            build=_sanitize_text(payload.get("build"), default.build),
            channel=_sanitize_text(payload.get("channel"), default.channel),
            released_at=_sanitize_text(payload.get("released_at"), default.released_at),
            notes_source=_sanitize_text(payload.get("notes_source"), default.notes_source),
        )
    except Exception:
        return default


def parse_changelog_sections(markdown_text: str) -> list[tuple[str, str]]:
    text = str(markdown_text or "")
    lines = text.splitlines()
    sections: list[tuple[str, str]] = []

    current_title = None
    current_body: list[str] = []
    heading_regex = re.compile(r"^\s*##\s+(.+?)\s*$")
    for raw_line in lines:
        line = str(raw_line)
        heading_match = heading_regex.match(line)
        if heading_match is not None:
            if current_title is not None:
                body_text = "\n".join(current_body).strip()
                sections.append((current_title, body_text))
            current_title = heading_match.group(1).strip()
            current_body = []
            continue
        if current_title is not None:
            current_body.append(line)

    if current_title is not None:
        body_text = "\n".join(current_body).strip()
        sections.append((current_title, body_text))

    if not sections:
        fallback = text.strip()
        if fallback:
            sections.append(("Notes", fallback))
    return sections


def load_changelog_sections(resource_dir: str, notes_source: str = "CHANGELOG.md") -> list[tuple[str, str]]:
    source = str(notes_source or "CHANGELOG.md").strip() or "CHANGELOG.md"
    changelog_path = os.path.join(resource_dir, source)
    try:
        with open(changelog_path, "r", encoding="utf-8") as handle:
            markdown_text = handle.read()
    except Exception:
        return []
    return parse_changelog_sections(markdown_text)


def show_build_info_modal(parent: Any, build_info: BuildInfo, changelog_sections: list[tuple[str, str]]) -> None:
    import tkinter as tk

    window = tk.Toplevel(parent)
    window.title("Version and Changelog")
    window.transient(parent)
    window.minsize(680, 520)
    window.configure(bg="#0f172a", highlightthickness=1, highlightbackground="#1e293b")

    header = tk.Frame(window, bg="#111827", relief=tk.FLAT, borderwidth=0, highlightthickness=1, highlightbackground="#1e293b")
    header.pack(fill=tk.X, padx=12, pady=(12, 8))
    tk.Label(
        header,
        text=f"Kuki Klikker v{build_info.version}",
        font=("Segoe UI", 12, "bold"),
        bg="#111827",
        fg="#f8fafc",
    ).pack(anchor="w", padx=10, pady=(9, 2))
    tk.Label(
        header,
        text=f"Build {build_info.build} | Channel: {build_info.channel} | Released: {build_info.released_at}",
        font=("Segoe UI", 9),
        bg="#111827",
        fg="#cbd5e1",
        justify=tk.LEFT,
    ).pack(anchor="w", padx=10, pady=(0, 8))

    body_card = tk.Frame(window, bg="#111827", relief=tk.FLAT, borderwidth=0, highlightthickness=1, highlightbackground="#1e293b")
    body_card.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 10))

    canvas = tk.Canvas(body_card, bg="#111827", highlightthickness=0, borderwidth=0)
    scrollbar = tk.Scrollbar(body_card, orient="vertical", command=canvas.yview)
    content = tk.Frame(canvas, bg="#111827")
    content_window = canvas.create_window((0, 0), window=content, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), pady=8)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 8), pady=8)

    def on_content_configure(_event=None):
        try:
            canvas.configure(scrollregion=canvas.bbox("all"))
        except Exception:
            pass

    def on_canvas_configure(event=None):
        if event is None:
            return
        try:
            canvas.itemconfigure(content_window, width=event.width)
        except Exception:
            pass

    content.bind("<Configure>", on_content_configure)
    canvas.bind("<Configure>", on_canvas_configure)

    sections = list(changelog_sections or [])
    if not sections:
        sections = [("No Changelog Available", "No changelog entries were bundled in this build.")]

    for idx, (section_title, section_body) in enumerate(sections):
        section_card = tk.Frame(content, bg="#0b1220", relief=tk.FLAT, borderwidth=0, highlightthickness=1, highlightbackground="#1f2937")
        section_card.pack(fill=tk.X, padx=6, pady=(0 if idx == 0 else 8, 0))
        tk.Label(
            section_card,
            text=section_title,
            font=("Segoe UI", 10, "bold"),
            bg="#0b1220",
            fg="#93c5fd",
            anchor="w",
            justify=tk.LEFT,
        ).pack(fill=tk.X, padx=10, pady=(8, 3))
        tk.Label(
            section_card,
            text=section_body or "-",
            font=("Segoe UI", 9),
            bg="#0b1220",
            fg="#dbeafe",
            justify=tk.LEFT,
            anchor="w",
            wraplength=620,
        ).pack(fill=tk.X, padx=10, pady=(0, 8))

    footer = tk.Frame(window, bg="#0f172a")
    footer.pack(fill=tk.X, padx=12, pady=(0, 12))
    tk.Button(
        footer,
        text="Close",
        width=12,
        command=window.destroy,
        bg="#dbeafe",
        fg="#0f172a",
    ).pack(side=tk.RIGHT)
