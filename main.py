import tkinter as tk
from tkinter import Text
from tkinter import ttk
from collections import deque
import os
import subprocess
import sys
import logging
import shutil
import tempfile
from PIL import Image, ImageTk, ImageDraw
import pygame
import random
import json
import time
import math
from datetime import date, timedelta
import threading
import uuid
import hashlib
import requests
import webbrowser
from app_paths import (
    migrate_legacy_save_file_if_needed as migrate_legacy_save_to_user_data,
    resolve_resource_dir,
    resolve_user_data_dir,
)
from counter_runtime import ClickRateTracker, PassiveIncomeAccumulator
from build_info import load_build_info, load_changelog_sections, show_build_info_modal
from click_feedback import compute_floating_text_layout, format_click_feedback_text
from economy_view_models import build_purchase_row_models, build_stats_hint_text as build_stats_hint_text_from_models
from economy import PlayerEconomyState, load_economy_engine
from event_window import build_community_goal_banner_view, build_event_window_view
from leaderboard_status import derive_sync_health
from playfab_sync import build_sync_status_text, friendly_online_refresh_text as _build_friendly_online_refresh_text
from dimensions import (
    CHRONO_RIFT_ID,
    DEFAULT_DIMENSION_ID,
    evaluate_dimension_gate_requirements,
    get_active_dimension_definition,
    get_active_dimension_modifiers,
    get_dimension_definition,
    normalize_dimension_state,
)
from save_state import (
    load_economy_state_from_payload as _load_economy_state_from_payload,
    normalize_first_billion_state as _normalize_first_billion_state,
    normalize_loaded_backpack as _normalize_loaded_backpack_state,
    resolve_dimensions_state as _resolve_dimensions_state,
    resolve_total_playtime_seconds as _resolve_total_playtime_seconds,
)
from save_storage import atomic_write_json, load_json_with_recovery
from sfx_assets import ensure_sfx_assets as ensure_sfx_files
from window_geometry import recenter_window_y_only, set_window_geometry_centered

APP_DISPLAY_NAME = "Kuki Klikker"
APP_ID = "KukiKlikker"
LEGACY_APP_ID = "CookieClicker"
LEGACY_CLOUD_SAVE_KEY = "CookieClickerSaveV2"


def _env_flag_enabled(name):
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


COOKIE_DEBUG = _env_flag_enabled("COOKIE_DEBUG")
COOKIE_DISABLE_AUDIO = _env_flag_enabled("COOKIE_DISABLE_AUDIO")
COOKIE_DEV_HEADLESS = _env_flag_enabled("COOKIE_DEV_HEADLESS")
COOKIE_DISABLE_UI_GATING = _env_flag_enabled("COOKIE_DISABLE_UI_GATING")
COOKIE_LOG_UI_HEALTH = _env_flag_enabled("COOKIE_LOG_UI_HEALTH")
DEBUG_RANDOM_SEED = 12345


def _env_int(name, default=0):
    raw_value = os.getenv(name, str(default)).strip()
    try:
        return int(raw_value)
    except Exception:
        try:
            return int(float(raw_value))
        except Exception:
            return int(default)


SMOKE_LOOP_TICKS = max(0, _env_int("COOKIE_SMOKE_LOOP_TICKS", 0))
SMOKE_LOOP_MODE = bool(SMOKE_LOOP_TICKS > 0)
SMOKE_LOOP_TIMEOUT_MS = max(500, _env_int("COOKIE_SMOKE_LOOP_TIMEOUT_MS", 12000))
RUNTIME_HEADLESS_MODE = bool(COOKIE_DEV_HEADLESS or SMOKE_LOOP_MODE)
ENABLE_UI_HEALTH_SUMMARY = bool(COOKIE_LOG_UI_HEALTH or COOKIE_DEBUG or COOKIE_DEV_HEADLESS or SMOKE_LOOP_MODE)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [cookie] %(message)s",
)
logger = logging.getLogger("cookie_clicker")
logger.setLevel(logging.DEBUG if COOKIE_DEBUG else logging.INFO)
if COOKIE_DEBUG:
    for noisy_logger_name in ("PIL", "urllib3", "requests"):
        logging.getLogger(noisy_logger_name).setLevel(logging.WARNING)

if COOKIE_DEBUG:
    random.seed(DEBUG_RANDOM_SEED)
    logger.debug("[DEBUG] COOKIE_DEBUG enabled; deterministic random seed=%s", DEBUG_RANDOM_SEED)

# Initialize pygame mixer for audio
AUDIO_AVAILABLE = True
if COOKIE_DISABLE_AUDIO or SMOKE_LOOP_MODE:
    AUDIO_AVAILABLE = False
    logger.info("Audio disabled by runtime flags.")
else:
    try:
        pygame.mixer.init()
    except Exception as exc:
        AUDIO_AVAILABLE = False
        logger.warning("Audio disabled (pygame mixer init failed): %s", exc)

# XP System variables (must be before root window creation)
level = 1
current_xp = 0
xp_for_next_level = 100
xp_bar = None
xp_label = None
xp_detail_label = None
community_goal_card = None
community_goal_header = None
community_goal_title_label = None
community_goal_detail_label = None
community_goal_progress_row = None
community_goal_progress_label = None
community_goal_title_var = None
community_goal_detail_var = None
community_goal_progress_var = None
community_goal_progress_canvas = None
community_goal_progress_fill_id = None
community_goal_open_button = None
community_goal_last_signature = None
community_event_window = None
community_event_poll_job = None

root = tk.Tk()
root.title(APP_DISPLAY_NAME)
DEFAULT_WINDOW_WIDTH = 1450
DEFAULT_WINDOW_HEIGHT = 900
root.minsize(1080, 800)
root.configure(bg="#eef3f8")
root.option_add("*Font", "{Segoe UI} 9")
COOKIE_BUTTON_SIZE = 156
if RUNTIME_HEADLESS_MODE:
    try:
        root.withdraw()
    except Exception:
        pass


def _set_window_geometry_centered(width, height):
    set_window_geometry_centered(root, width, height)


def _recenter_window_y_only():
    recenter_window_y_only(root, fallback_height=DEFAULT_WINDOW_HEIGHT)


_set_window_geometry_centered(DEFAULT_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT)

UI_SURFACE = "#f8fafc"
UI_CARD = "#ffffff"
UI_BORDER = "#d0dbe8"
UI_TEXT_PRIMARY = "#0f172a"
UI_TEXT_MUTED = "#475569"
UI_ACCENT = "#1d4ed8"
TOAST_BG = "#0f172a"
TOAST_FRAME_BG = "#0b1220"
TOAST_BORDER = "#1f2937"
MODAL_BG = "#0f172a"
MODAL_CARD_BG = "#111827"
MODAL_BORDER = "#1e293b"
MODAL_TEXT = "#f8fafc"
MODAL_TEXT_MUTED = "#cbd5e1"
ECONOMY_PANEL_BG = "#eff6ff"
ECONOMY_CARD_BG = "#ffffff"
ECONOMY_CARD_HOVER_BG = "#f6fbff"
ECONOMY_CARD_HOVER_BORDER = "#93c5fd"
ECONOMY_BUTTON_BG = "#dcfce7"
ECONOMY_BUTTON_HOVER_BG = "#bbf7d0"
ECONOMY_BUTTON_DISABLED_BG = "#e2e8f0"
ECONOMY_TRANSITION_STEPS = 8
ECONOMY_TRANSITION_DELAY_MS = 14

label = tk.Label(
    root,
    text=f"Welcome to {APP_DISPLAY_NAME}!",
    font=("Segoe UI", 11, "bold"),
    fg=UI_TEXT_PRIMARY,
    bg=UI_CARD,
    highlightthickness=1,
    highlightbackground=UI_BORDER,
    padx=10,
    pady=5,
)
label.pack(pady=(10, 8))

# XP card at the top
xp_card = tk.Frame(root, bg="#0f172a", relief=tk.FLAT, borderwidth=0, highlightbackground="#334155", highlightthickness=1)
xp_card.pack(pady=(6, 5), padx=10, fill=tk.X)

xp_header = tk.Frame(xp_card, bg="#0f172a")
xp_header.pack(fill=tk.X, padx=10, pady=(7, 2))

xp_label = tk.Label(
    xp_header,
    text=f"Level {level}",
    font=("Segoe UI", 10, "bold"),
    fg="#f8fafc",
    bg="#0f172a"
)
xp_label.pack(side=tk.LEFT)

xp_detail_label = tk.Label(
    xp_header,
    text=f"{current_xp}/{xp_for_next_level} XP",
    font=("Segoe UI", 9),
    fg="#93c5fd",
    bg="#0f172a"
)
xp_detail_label.pack(side=tk.RIGHT)

xp_bar = tk.Canvas(xp_card, height=24, bg="#0b1220", highlightthickness=0, borderwidth=0)
xp_bar.pack(padx=10, pady=(0, 8), fill=tk.X)

community_goal_title_var = tk.StringVar(
    value="🏁 Community Goal: Prestige Marathon (70 resets)"
)
community_goal_detail_var = tk.StringVar(value="Connecting to event data...")
community_goal_progress_var = tk.StringVar(value="0.0%")

community_goal_card = tk.Frame(
    root,
    bg="#1e1b4b",
    relief=tk.FLAT,
    borderwidth=0,
    highlightthickness=1,
    highlightbackground="#4338ca",
)
community_goal_card.pack(fill=tk.X, padx=10, pady=(0, 6))

community_goal_header = tk.Frame(community_goal_card, bg="#1e1b4b")
community_goal_header.pack(fill=tk.X, padx=10, pady=(7, 2))

community_goal_title_label = tk.Label(
    community_goal_header,
    textvariable=community_goal_title_var,
    font=("Segoe UI", 10, "bold"),
    fg="#e0e7ff",
    bg="#1e1b4b",
    anchor="w",
)
community_goal_title_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

community_goal_open_button = tk.Button(
    community_goal_header,
    text="View Board",
    font=("Segoe UI", 8, "bold"),
    fg="#312e81",
    bg="#c7d2fe",
    activebackground="#a5b4fc",
    activeforeground="#1e1b4b",
    relief=tk.FLAT,
    borderwidth=0,
    padx=8,
    pady=2,
    command=lambda: ((globals().get("open_playfab_leaderboard") or (lambda: None))()),
    cursor="hand2",
)
community_goal_open_button.pack(side=tk.RIGHT, padx=(8, 0))

community_goal_detail_label = tk.Label(
    community_goal_card,
    textvariable=community_goal_detail_var,
    font=("Segoe UI", 9),
    fg="#c7d2fe",
    bg="#1e1b4b",
    anchor="w",
    justify=tk.LEFT,
)
community_goal_detail_label.pack(fill=tk.X, padx=10, pady=(0, 5))

community_goal_progress_row = tk.Frame(community_goal_card, bg="#1e1b4b")
community_goal_progress_row.pack(fill=tk.X, padx=10, pady=(0, 8))

community_goal_progress_canvas = tk.Canvas(
    community_goal_progress_row,
    height=16,
    bg="#111827",
    highlightthickness=1,
    highlightbackground="#4f46e5",
    borderwidth=0,
)
community_goal_progress_canvas.pack(side=tk.LEFT, fill=tk.X, expand=True)
community_goal_progress_fill_id = community_goal_progress_canvas.create_rectangle(
    0, 0, 0, 16, fill="#6366f1", outline=""
)

community_goal_progress_label = tk.Label(
    community_goal_progress_row,
    textvariable=community_goal_progress_var,
    font=("Segoe UI", 9, "bold"),
    fg="#e0e7ff",
    bg="#1e1b4b",
    width=7,
    anchor="e",
)
community_goal_progress_label.pack(side=tk.LEFT, padx=(8, 0))

community_goal_progress_canvas.bind("<Configure>", lambda _event: (globals().get("update_community_goal_banner", lambda: None))())
community_goal_card.pack_forget()

main_frame = tk.Frame(root, borderwidth=0, highlightthickness=0, bg=root.cget("bg"))
main_frame.pack(fill=tk.BOTH, expand=True, padx=0, pady=8)

left_panel = tk.Frame(main_frame, borderwidth=0, highlightthickness=0, bg=root.cget("bg"))
left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=0)

right_panel = tk.Frame(
    main_frame,
    width=320,
    bg=ECONOMY_PANEL_BG,
    relief=tk.FLAT,
    borderwidth=0,
    highlightthickness=1,
    highlightbackground=UI_BORDER,
)
right_panel.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
right_panel.pack_propagate(False)

# Text area to display number of button clicks

clicks = 0
click_multiplier = 1.0
upgrade_cost = 100
offline_level = 0
offline_max_level = 100
offline_upgrade_purchased = False
crit_chance_level = 0
crit_chance_max_level = 40
crit_power_level = 0
crit_power_max_level = 30
xp_boost_level = 0
xp_boost_max_level = 50
economy_state = PlayerEconomyState()
passive_cps_buffer = 0.0
building_info_labels = {}
building_buy_buttons = {}
economy_upgrade_info_labels = {}
economy_upgrade_buy_buttons = {}
economy_item_frames = {}
economy_section_labels = []
economy_pin_buttons = {}
economy_building_order = []
economy_upgrade_order = []
buildings_header_label = None
upgrades_header_label = None
pinned_purchase_keys = set()
economy_pinned_layout_signature = None
MAX_PINNED_PURCHASES = 3
buy_mode_buttons = {}
buy_mode = "x1"
BUY_MODE_ORDER = ("x1", "x10", "x100", "max")
BUY_MODE_TARGETS = {"x1": 1, "x10": 10, "x100": 100, "max": None}
BUY_MODE_LABELS = {"x1": "x1", "x10": "x10", "x100": "x100", "max": "MAX"}
buy_mode_status_var = tk.StringVar(value="Bulk Buy: x1")
buy_mode_selector_card = None
buy_mode_status_label = None
prestige_button = None
dimensions_button = None
chrono_shop_button = None
prestige_status_var = tk.StringVar(value="Prestige: +0 PPs")
merchant_button = None
merchant_amount_label = None
merchant_amount_entry = None
merchant_amount_hint_label = None
merchant_odds_label = None
merchant_quickbet_frame = None
merchant_active = False
merchant_spawn_job = None
merchant_timeout_job = None
MERCHANT_MIN_DELAY_MS = 5 * 60 * 1000
MERCHANT_MAX_DELAY_MS = 15 * 60 * 1000
MERCHANT_VISIBLE_MS = 30 * 1000
if COOKIE_DEBUG:
    MERCHANT_MIN_DELAY_MS = 3 * 1000
    MERCHANT_MAX_DELAY_MS = 9 * 1000
    MERCHANT_VISIBLE_MS = 12 * 1000
random_event_job = None
rift_event_job = None
rift_event_next_due_ts = 0.0
rift_event_modal_open = False
crit_frenzy_until_ts = 0.0
festival_until_ts = 0.0
nagyapa_blessing_until_ts = 0.0
xp_frenzy_until_ts = 0.0
bad_luck_purchases_remaining = 0
level_click_burst_until_ts = 0.0
level_cps_burst_until_ts = 0.0
rift_overdrive_until_ts = 0.0
chrono_shards = 0
chrono_shop_levels = {}
PLAYFAB_FIXED_TITLE_ID = "1661A7"
PLAYFAB_FIXED_STAT_NAME = "HighScore"
PLAYFAB_FIXED_LEADERBOARD_NAME = "CookieLeaderboard"
playfab_title_id = PLAYFAB_FIXED_TITLE_ID
playfab_stat_name = PLAYFAB_FIXED_STAT_NAME
playfab_leaderboard_name = PLAYFAB_FIXED_LEADERBOARD_NAME
playfab_cps_stat_name = os.getenv("PLAYFAB_CPS_STAT_NAME", "CurrentCPS").strip() or "CurrentCPS"
playfab_level_stat_name = os.getenv("PLAYFAB_LEVEL_STAT_NAME", "PlayerLevel").strip() or "PlayerLevel"
playfab_prestige_stat_name = os.getenv("PLAYFAB_PRESTIGE_STAT_NAME", "PrestigeResets").strip() or "PrestigeResets"
playfab_achievements_stat_name = os.getenv("PLAYFAB_ACHIEVEMENTS_STAT_NAME", "AchievementsCount").strip() or "AchievementsCount"
playfab_playtime_stat_name = os.getenv("PLAYFAB_PLAYTIME_STAT_NAME", "TotalPlaytimeSec").strip() or "TotalPlaytimeSec"
playfab_updated_stat_name = os.getenv("PLAYFAB_UPDATED_STAT_NAME", "LastUpdatedTs").strip() or "LastUpdatedTs"
playfab_goal_progress_stat_name = (
    os.getenv("PLAYFAB_GOAL_PROGRESS_STAT_NAME", "PrestigeMarathonResets").strip()
    or "PrestigeMarathonResets"
)
playfab_goal_reached_ts_stat_name = (
    os.getenv("PLAYFAB_GOAL_REACHED_TS_STAT_NAME", "PrestigeMarathonReachedTs").strip()
    or "PrestigeMarathonReachedTs"
)
playfab_score_hi_stat_name = os.getenv("PLAYFAB_SCORE_HI_STAT_NAME", "HighScoreHi").strip() or "HighScoreHi"
playfab_score_lo_stat_name = os.getenv("PLAYFAB_SCORE_LO_STAT_NAME", "HighScoreLo").strip() or "HighScoreLo"
playfab_display_name = os.getenv("PLAYFAB_DISPLAY_NAME", "").strip()
playfab_custom_id = os.getenv("PLAYFAB_CUSTOM_ID", "").strip()
playfab_session_ticket = None
playfab_player_id = None
playfab_last_submitted_score = 0
playfab_last_submitted_score_hi = 0
playfab_last_submitted_score_lo = 0
playfab_last_submitted_goal_progress = 0
playfab_last_submitted_goal_reached_ts = 0
playfab_last_submitted_cps = 0
playfab_last_submitted_level = 0
playfab_last_submitted_prestige = 0
playfab_last_submitted_achievements = 0
playfab_last_submitted_playtime = 0
playfab_last_submit_ts = 0.0
playfab_auto_sync_job = None
playfab_sync_in_progress = False
playfab_last_sync_error = ""
playfab_last_sync_status = "Connecting to online features..."
playfab_cached_leaderboard_entries = []
playfab_cached_around_entries = []
playfab_cached_me_entry = None
playfab_cached_score_hi_by_player = {}
playfab_cached_score_lo_by_player = {}
playfab_cached_goal_progress_by_player = {}
playfab_cached_goal_reached_ts_by_player = {}
playfab_cached_cps_by_player = {}
playfab_cached_level_by_player = {}
playfab_cached_prestige_by_player = {}
playfab_cached_achievements_by_player = {}
playfab_cached_playtime_by_player = {}
playfab_cached_updated_by_player = {}
playfab_live_player_count = 0
playfab_live_player_last_calc_ts = 0.0
playfab_last_leaderboard_sync_ts = 0.0
playfab_last_success_sync_ts = 0.0
playfab_next_sync_due_ts = 0.0
playfab_sync_fail_streak = 0
playfab_local_last_saved_ts = 0.0
playfab_cloud_status = "Cloud backup not synced yet."
playfab_cloud_last_error = ""
playfab_cloud_last_uploaded_hash = ""
playfab_cloud_last_uploaded_ts = 0.0
playfab_cloud_pull_done = False
playfab_cloud_remote_newer_available = False
playfab_cloud_remote_saved_ts = 0.0
playfab_first_billion_state = {
    "achieved": False,
    "player_id": "",
    "display_name": "",
    "score": 0,
    "updated_ts": 0,
}
playfab_first_billion_announced_id = ""
playfab_first_billion_source = "local"
playfab_first_billion_last_error = ""
playfab_prestige_marathon_state = {
    "achieved": False,
    "player_id": "",
    "display_name": "",
    "score": 0,
    "updated_ts": 0,
    "total_progress": 0,
}
playfab_prestige_marathon_announced_id = ""
prestige_marathon_baseline_resets = -1
prestige_marathon_contribution_reached_ts = 0
prestige_marathon_last_contribution_value = 0
prestige_marathon_frozen_contribution = -1
auto_update_check_in_progress = False
auto_update_download_in_progress = False
auto_update_poll_job = None
auto_update_last_check_ts = 0.0
auto_update_last_error = ""
auto_update_status = "Updater: idle."
auto_update_available = False
auto_update_remote_manifest = {}
auto_update_download_bytes = 0
auto_update_download_total_bytes = 0
auto_update_download_version = ""
auto_update_ready_path = ""
auto_update_ready_version = ""
auto_update_last_notified_version = ""
auto_update_startup_enforce_ran = False
auto_update_forced_install_job = None
app_build_info = None
app_changelog_sections = []
offline_summary_pending = None
daily_reward_streak_days = 0
daily_reward_last_claim_date = ""
daily_reward_startup_check_ran = False
momentum_value = 0.0
momentum_last_update_ts = 0.0
momentum_last_click_ts = 0.0
click_upgrade_info_label = None
click_upgrade_buy_button = None
offline_upgrade_info_label = None
offline_upgrade_buy_button = None
crit_chance_upgrade_info_label = None
crit_chance_upgrade_buy_button = None
crit_power_upgrade_info_label = None
crit_power_upgrade_buy_button = None
xp_boost_upgrade_info_label = None
xp_boost_upgrade_buy_button = None
upgrades_canvas = None
upgrades_scrollbar = None
upgrades_content_frame = None
shop_sidebar_header = None
shop_sidebar_toggle_button = None
upgrade_icons = {}
building_icons = {}
building_icons_by_dimension = {}
status_ui_icons = {}
space_click_lock = False
volume_percent = 70.0
sfx_volume_percent = 80.0
sfx_enabled = True
compact_ui_enabled = False
compact_activity_expanded = False
shop_sidebar_collapsed = False
current_song = None
current_skin = None
current_background = "white"
starter_playlist_active = False
secret_song_revealed = False
music_playlist_job = None
playtime_total_base_seconds = 0.0
playtime_session_start_perf = time.perf_counter()
playtime_counter_job = None
dimensions_state = normalize_dimension_state(None)
dimension_modifiers_cache = get_active_dimension_modifiers(dimensions_state)
dimension_profiles = {}
dimension_entered_ids = {DEFAULT_DIMENSION_ID}
time_lab_purchase_count = 0
time_lab_ownership_confirmed = False
reactor_split_migration_done = False
cookie_photo = None
sfx_sounds = {}
sfx_last_play_times = {}
FORCED_SFX_KEYS = {"teleport", "portal"}
PLAYFAB_ACHIEVEMENT_MASTER_TITLE = "Completionist"
PARADOX_BUILDING_NAME_OVERRIDES = {
    "cursor": "Rift Drone",
    "assistant": "Paradox Acolyte",
    "oven": "Chrono Kiln",
    "bakery": "Temporal Foundry",
    "factory": "Singularity Factory",
    "mine": "Void Excavator",
    "portal": "Dimensional Gate",
    "reactor": "Entropy Reactor",
    "time_lab": "Paradox Core",
}

# Backpack/Inventory system
backpack = {
    "songs": set(),
    "skins": set(),
    "backgrounds": set()
}

RESOURCE_DIR = resolve_resource_dir()
USER_DATA_DIR = resolve_user_data_dir(APP_ID)


def _platform_user_data_base_dir():
    if os.name == "nt":
        return os.getenv("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support")
    return os.getenv("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")


LEGACY_USER_DATA_DIR = os.path.join(_platform_user_data_base_dir(), LEGACY_APP_ID)
# Keep SCRIPT_DIR alias for compatibility with older code paths.
SCRIPT_DIR = RESOURCE_DIR
LEGACY_SAVE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "savegame.json")
SAVE_FILE = os.path.join(USER_DATA_DIR, "savegame.json")
SAVE_BACKUP_FILE = os.path.join(USER_DATA_DIR, "savegame.backup.json")
SAVE_CORRUPT_ARCHIVE_PREFIX = "savegame.corrupt"
PLAYFAB_IDENTITY_FILE = os.path.join(USER_DATA_DIR, "playfab_identity.json")
# Songs directory (moved under root\songs)
SONGS_DIR = os.path.join(RESOURCE_DIR, "songs")
SFX_DIR = os.path.join(USER_DATA_DIR, "sounds", "sfx")
WINDOW_ICON_ICO = os.path.join(RESOURCE_DIR, "game_icon.ico")
WINDOW_ICON_PNG = os.path.join(RESOURCE_DIR, "game_icon.png")
WINDOW_ICON_SOURCES = (
    os.path.join(RESOURCE_DIR, "skins", "cookie.jpg"),
    os.path.join(RESOURCE_DIR, "cookie.jpg"),
)
ECONOMY_CONFIG_FILE = os.path.join(RESOURCE_DIR, "economy_config.json")
BUILD_INFO_FILE = os.path.join(RESOURCE_DIR, "build_info.json")
CHANGELOG_FILE = os.path.join(RESOURCE_DIR, "CHANGELOG.md")
UPDATE_CACHE_DIR = os.path.join(USER_DATA_DIR, "updates")
UPDATE_STATE_FILE = os.path.join(USER_DATA_DIR, "update_state.json")


def _migrate_legacy_user_data_dir():
    if os.path.abspath(USER_DATA_DIR) == os.path.abspath(LEGACY_USER_DATA_DIR):
        return
    if not os.path.isdir(LEGACY_USER_DATA_DIR):
        return
    try:
        for entry_name in os.listdir(LEGACY_USER_DATA_DIR):
            legacy_path = os.path.join(LEGACY_USER_DATA_DIR, entry_name)
            target_path = os.path.join(USER_DATA_DIR, entry_name)
            if os.path.exists(target_path):
                continue
            try:
                shutil.move(legacy_path, target_path)
            except Exception:
                continue
    except Exception:
        return


_migrate_legacy_user_data_dir()

if not migrate_legacy_save_to_user_data(SAVE_FILE, LEGACY_SAVE_FILE):
    # Best effort migration; no hard failure needed.
    pass
app_build_info = load_build_info(RESOURCE_DIR)
app_changelog_sections = load_changelog_sections(
    RESOURCE_DIR,
    app_build_info.notes_source,
)
economy_engine = load_economy_engine(ECONOMY_CONFIG_FILE)
crit_chance_max_level = economy_engine.upgrade_max_level("crit_chance")
crit_power_max_level = economy_engine.upgrade_max_level("crit_power")
xp_boost_max_level = economy_engine.upgrade_max_level("xp_boost")


def _build_cookie_window_icon():
    """Generate a crisp cookie icon from existing cookie art."""
    source_path = None
    for candidate in WINDOW_ICON_SOURCES:
        if os.path.exists(candidate):
            source_path = candidate
            break
    if source_path is None:
        return False

    try:
        icon_size = 512
        source = Image.open(source_path).convert("RGB").resize(
            (icon_size, icon_size),
            Image.Resampling.LANCZOS,
        )
        icon = Image.new("RGBA", (icon_size, icon_size), (0, 0, 0, 0))
        mask = Image.new("L", (icon_size, icon_size), 0)
        mask_draw = ImageDraw.Draw(mask)
        inset = 18
        mask_draw.ellipse(
            (inset, inset, icon_size - inset - 1, icon_size - inset - 1),
            fill=255,
        )
        icon.paste(source.convert("RGBA"), (0, 0), mask)

        # Add subtle edge so icon stays readable on light/dark taskbars.
        draw = ImageDraw.Draw(icon)
        draw.ellipse(
            (inset, inset, icon_size - inset - 1, icon_size - inset - 1),
            outline=(105, 62, 36, 255),
            width=14,
        )
        draw.ellipse(
            (inset + 10, inset + 10, icon_size - inset - 11, icon_size - inset - 11),
            outline=(255, 236, 184, 170),
            width=4,
        )

        icon.save(WINDOW_ICON_PNG, format="PNG")
        icon.save(
            WINDOW_ICON_ICO,
            format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
        return True
    except Exception as exc:
        logger.warning("Could not build window icon: %s", exc)
        return False


def setup_window_icon():
    """Apply game window icon, generating one if necessary."""
    try:
        if not (os.path.exists(WINDOW_ICON_ICO) and os.path.exists(WINDOW_ICON_PNG)):
            _build_cookie_window_icon()

        icon_png = WINDOW_ICON_PNG if os.path.exists(WINDOW_ICON_PNG) else None
        if icon_png is None:
            for fallback in WINDOW_ICON_SOURCES:
                if os.path.exists(fallback):
                    icon_png = fallback
                    break
        if icon_png is not None:
            icon_photo = ImageTk.PhotoImage(Image.open(icon_png))
            root.iconphoto(True, icon_photo)
            root._window_icon_photo = icon_photo

        if os.path.exists(WINDOW_ICON_ICO):
            try:
                root.iconbitmap(WINDOW_ICON_ICO)
            except Exception:
                pass
    except Exception as exc:
        logger.warning("Could not apply window icon: %s", exc)


setup_window_icon()


def ensure_sfx_assets():
    try:
        ensure_sfx_files(SFX_DIR, SFX_PRESETS)
    except Exception as exc:
        logger.warning("Could not prepare sound effects: %s", exc)


def apply_sfx_volume():
    if not AUDIO_AVAILABLE:
        return
    sfx_gain = max(0.0, min(1.0, sfx_volume_percent / 100.0))
    final_gain = sfx_gain
    for sound in sfx_sounds.values():
        try:
            sound.set_volume(final_gain)
        except Exception:
            pass


def load_sfx_assets():
    sfx_sounds.clear()
    if not AUDIO_AVAILABLE:
        return
    ensure_sfx_assets()
    for sound_key in SFX_PRESETS:
        path = os.path.join(SFX_DIR, f"{sound_key}.wav")
        if not os.path.exists(path):
            continue
        try:
            sfx_sounds[sound_key] = pygame.mixer.Sound(path)
        except Exception:
            continue
    teleport_candidates = (
        os.path.join(SFX_DIR, "teleport.ogg"),
        os.path.join(RESOURCE_DIR, "sounds", "sfx", "teleport.ogg"),
        os.path.join(SFX_DIR, "teleport.wav"),
        os.path.join(RESOURCE_DIR, "sounds", "sfx", "teleport.wav"),
    )
    for path in teleport_candidates:
        if not os.path.exists(path):
            continue
        try:
            sfx_sounds["teleport"] = pygame.mixer.Sound(path)
            break
        except Exception:
            continue
    portal_candidates = (
        os.path.join(SFX_DIR, "portal.mp3"),
        os.path.join(RESOURCE_DIR, "sounds", "sfx", "portal.mp3"),
        os.path.join(SFX_DIR, "portal.ogg"),
        os.path.join(RESOURCE_DIR, "sounds", "sfx", "portal.ogg"),
        os.path.join(SFX_DIR, "portal.wav"),
        os.path.join(RESOURCE_DIR, "sounds", "sfx", "portal.wav"),
    )
    for path in portal_candidates:
        if not os.path.exists(path):
            continue
        try:
            sfx_sounds["portal"] = pygame.mixer.Sound(path)
            break
        except Exception:
            continue
    apply_sfx_volume()


def play_sfx(sound_key):
    force_play = str(sound_key or "").strip() in FORCED_SFX_KEYS
    if not force_play and not sfx_enabled:
        return
    now = time.perf_counter()
    cooldown = float(SFX_COOLDOWNS.get(sound_key, 0.0))
    last_played = float(sfx_last_play_times.get(sound_key, 0.0))
    if cooldown > 0 and (now - last_played) < cooldown:
        return
    sound = sfx_sounds.get(sound_key)
    if sound is None:
        return
    try:
        if force_play:
            # Forced dimension SFX should remain audible even when SFX are muted.
            sound.set_volume(1.0)
        sound.play()
        sfx_last_play_times[sound_key] = now
    except Exception:
        pass


# Song shop data
SONGS = {
    "cigany": {"name": "Dr. Cigány", "price": 0},
    "tesztoszteron": {"name": "Tesztoszteron", "price": 0},
    "minecraft": {"name": "Minecraft", "price": 50000},
    "palinka": {"name": "Pálinka Dal", "price": 250000},
    "badpiggies": {"name": "Bad Piggies", "price": 1000000},
    "danza": {"name": "Danza Kuduro", "price": 3500000},
    "lakatos": {"name": "Gyóntatós mix", "price": 12000000},
    "gaspar": {"name": "Forog a Föld", "price": 30000000},
    "nagyapa": {"name": "Nagyapa dala", "price": 80000000},
    "gucci": {"name": "Kisé - GUCCI", "price": 500000},
    "arconkoplek": {"name": "Béla - Arcon Köplék", "price": 7500000},
    "rostas": {"name": "Secret!!!", "price": 100000000},
    "pvz": {"name": "Plants vs. Zombies", "price": 9000000},
    "euro": {"name": "A zsebembe nem férnek az eurók Porsche-s Norbinak", "price": 999999999},
    "meres": {"name": "Grandmasta Pete - Mérés", "price": 15000000},
}
SECRET_SONG_KEY = "rostas"
SECRET_SONG_APPEAR_CHANCE = 0.02
SECRET_SONG_APPEAR_CHANCE_DEBUG = 1.0
DEFAULT_FREE_SONG_KEYS = ("cigany", "tesztoszteron")
PARADOX_DEFAULT_FREE_SONG_KEYS = ("illuminati",)
STARTER_PLAYLIST_POLL_MS = 450

# Skin shop data
SKINS = {
    "cookie": {"name": "Classic Cookie", "price": 0},
    "golden": {"name": "Golden Cookie", "price": 75000},
    "pityesz": {"name": "Pityesz the Driver", "price": 400000},
    "badpiggies": {"name": "Bad Piggies", "price": 1800000},
    "gaspar": {"name": "Gáspár Laci", "price": 10000000},
    "lakatos": {"name": "Lakatos Brendon", "price": 25000000},
    "hiller": {"name": "Nagyapa", "price": 75000000},
    "mcisti": {"name": "MC Isti", "price": 1500000},
    "najk": {"name": "Nájk Család", "price": 3000000},
    "bartos": {"name": "Bartos", "price": 6000000},
    "sunporkolt": {"name": "Sunpörkölt", "price": 200000},
    "pvz": {"name": "Plants vs. Zombies", "price": 9000000},
    "gambling": {"name": "Poker", "price": 12500000},
    "viktor": {"name": "Orbán Viktor", "price": 5000000},
}

# Background data
BACKGROUNDS = {
    "white": {"name": "White", "color": "white", "price": 0},
    "kunu": {"name": "Kunu Márió", "color": "", "price": 40000},
    "mcisti": {"name": "MC Isti", "color": "", "price": 300000},
    "badpiggies": {"name": "Bad Piggies", "color": "#7CB342", "price": 1500000},
    "pietro": {"name": "Pietro is calling", "color": "#3b82f6", "price": 4000000},
    "gaspar": {"name": "Gáspár Laci", "color": "#f59e0b", "price": 9500000},
    "kerszkolbaszt": {"name": "Kérsz kolbászt?", "color": "#4E3E09", "price": 22000000},
    "lakatos": {"name": "Lakatos Brendon", "color": "#8D6E63", "price": 40000000},
    "manface": {"name": "Roblox Man Face", "color": "#374151", "price": 65000000},
    "nagyapazaszlo": {"name": "Nagyapa zászlaja", "color": "lightcoral", "price": 95000000},
    "bartos": {"name": "Bartos", "color": "#db2777", "price": 6000000},
    "pvz": {"name": "Plants vs. Zombies", "color": "#16a34a", "price": 9000000},
    "gambling": {"name": "Poker", "color": "#1e293b", "price": 12500000},
    "viktor": {"name": "Orbán Viktor", "color": "#1e40af", "price": 5000000},
}


def _title_from_asset_key(asset_key):
    clean = str(asset_key or "").replace("_", " ").replace("-", " ").strip()
    if not clean:
        return "Unknown"
    return " ".join(part.capitalize() for part in clean.split())


def _scan_asset_keys(folder_path, exts):
    keys = set()
    try:
        for filename in os.listdir(folder_path):
            full_path = os.path.join(folder_path, filename)
            if not os.path.isfile(full_path):
                continue
            name, ext = os.path.splitext(filename)
            if ext.lower() in exts and name.strip():
                keys.add(name.strip())
    except Exception:
        return set()
    return keys


def sync_cosmetic_catalogs_with_assets(resource_dir):
    """
    Keep cosmetic catalogs aligned with files in songs/skins/backgrounds.
    Missing entries are auto-added with default metadata so they show up in-game.
    """
    songs_dir = os.path.join(resource_dir, "songs")
    skins_dir = os.path.join(resource_dir, "skins")
    backgrounds_dir = os.path.join(resource_dir, "backgrounds")

    song_keys = _scan_asset_keys(songs_dir, {".mp3"})
    skin_keys = _scan_asset_keys(skins_dir, {".png", ".jpg", ".jpeg"})
    background_keys = _scan_asset_keys(backgrounds_dir, {".png", ".jpg", ".jpeg"})

    added_songs = []
    added_skins = []
    added_backgrounds = []

    for key in sorted(song_keys):
        if key not in SONGS:
            SONGS[key] = {
                "name": _title_from_asset_key(key),
                "price": 5000000,
            }
            added_songs.append(key)

    for key in sorted(skin_keys):
        if key not in SKINS:
            default_price = 0 if key == "cookie" else 2500000
            SKINS[key] = {
                "name": _title_from_asset_key(key),
                "price": int(default_price),
            }
            added_skins.append(key)

    for key in sorted(background_keys):
        if key not in BACKGROUNDS:
            BACKGROUNDS[key] = {
                "name": _title_from_asset_key(key),
                "color": "",
                "price": 3000000,
            }
            added_backgrounds.append(key)

    optional_skin_keys = {"cookie"}
    optional_background_keys = {"white", "grey"}

    missing_song_files = sorted([key for key in SONGS.keys() if key not in song_keys])
    missing_skin_files = sorted(
        [key for key in SKINS.keys() if key not in skin_keys and key not in optional_skin_keys]
    )
    missing_background_files = sorted(
        [
            key
            for key in BACKGROUNDS.keys()
            if key not in background_keys and key not in optional_background_keys
        ]
    )

    return {
        "added_songs": added_songs,
        "added_skins": added_skins,
        "added_backgrounds": added_backgrounds,
        "missing_song_files": missing_song_files,
        "missing_skin_files": missing_skin_files,
        "missing_background_files": missing_background_files,
    }


cosmetic_catalog_sync_report = sync_cosmetic_catalogs_with_assets(RESOURCE_DIR)
try:
    if cosmetic_catalog_sync_report["added_songs"]:
        logger.info("Cosmetics sync: auto-added songs %s", cosmetic_catalog_sync_report["added_songs"])
    if cosmetic_catalog_sync_report["added_skins"]:
        logger.info("Cosmetics sync: auto-added skins %s", cosmetic_catalog_sync_report["added_skins"])
    if cosmetic_catalog_sync_report["added_backgrounds"]:
        logger.info(
            "Cosmetics sync: auto-added backgrounds %s",
            cosmetic_catalog_sync_report["added_backgrounds"],
        )
    if cosmetic_catalog_sync_report["missing_song_files"]:
        logger.warning("Song entries missing files: %s", cosmetic_catalog_sync_report["missing_song_files"])
    if cosmetic_catalog_sync_report["missing_skin_files"]:
        logger.warning("Skin entries missing files: %s", cosmetic_catalog_sync_report["missing_skin_files"])
    if cosmetic_catalog_sync_report["missing_background_files"]:
        logger.warning(
            "Background entries missing files: %s",
            cosmetic_catalog_sync_report["missing_background_files"],
        )
except Exception:
    pass


# Store background image reference
background_image_tk = None
background_image_pil = None
background_source_pil = None
background_resize_job = None
background_parallax_job = None
BACKGROUND_PARALLAX_PADDING = 0
BACKGROUND_PARALLAX_MAX_SHIFT = 12
BACKGROUND_PARALLAX_SMOOTHING = 0.18
BACKGROUND_PARALLAX_REST_EPSILON = 0.05
background_parallax_target_x = 0.0
background_parallax_target_y = 0.0
background_parallax_current_x = 0.0
background_parallax_current_y = 0.0
root_backdrop_photo = None
faux_transparent_backdrop_job = None
faux_transparent_force_refresh = False

# VFX state
effects_canvas = None
effects_enabled = True
effects_particles = deque()
floating_text_effects = deque()
effects_backdrop_item_id = None
effects_backdrop_photo = None
effects_backdrop_key = None
effects_backdrop_retry_job = None
vfx_tick_job = None
vfx_last_frame_time = None
ambient_spawn_job = None
xp_pulse_job = None
xp_pulse_strength = 0.0
xp_sheen_phase = 0.0
xp_levelup_flash_until_ts = 0.0
xp_bar_anim_job = None
xp_display_progress_ratio = 0.0
xp_display_level = 1
xp_last_target_progress_ratio = 0.0
xp_gain_burst_until_ts = 0.0
xp_gain_burst_strength = 0.0
xp_gain_burst_from_ratio = 0.0
xp_gain_burst_to_ratio = 0.0
xp_gain_indicator_strength = 0.0
xp_gain_indicator_center_ratio = 0.0
xp_gain_indicator_last_ts = 0.0
upgrade_beacon_job = None
upgrade_beacon_active = False
upgrade_beacon_phase = 0
merchant_pulse_job = None
cookie_squish_job = None
cookie_squish_items = []
floating_text_layout_state = {}
event_signature_items = {}
event_signature_phase = 0.0
festival_confetti_spawn_budget = 0.0
MAX_EFFECT_PARTICLES = 240
MAX_FLOATING_TEXTS = 20
AMBIENT_EFFECTS_ENABLED = False
EFFECTS_CANVAS_MIN_SIZE = 620
EFFECTS_CANVAS_SIDE_PADDING_X = 320
EFFECTS_CANVAS_SIDE_PADDING_Y = 280
CLICK_UI_REFRESH_MIN_INTERVAL_SEC = 0.045
CLICK_UI_PANEL_REFRESH_MIN_INTERVAL_SEC = 0.32
CLICK_RATE_SAMPLE_WINDOW_SEC = 1.2
SECRET_AUTOCLICKER_THRESHOLD_CPS = 20.0
CLICK_XP_SOURCE_SCALAR = 0.25
QUEST_REWARD_BUFF_MULTIPLIER = 4.4
QUEST_REWARD_BASE_FLAT_XP = 240
QUEST_REWARD_TARGET_BONUS_EXP = 0.23
QUEST_REWARD_MAX_XP = 30_000_000
LEVEL_REWARD_XP_DAMPING = 0.22
LEVEL_REWARD_ANTI_FARM_MIN_SCALE = 0.18
LEVEL_REWARD_SOFTCAP_START_ANCHOR_RATIO = 0.10
LEVEL_REWARD_SOFTCAP_EXPONENT = 0.58
LEVEL_REWARD_SOFTCAP_HARD_CAP_RATIO = 0.36
LEVEL20_REWARD_XP_DAMPING_EXPONENT = 1.35
LEVEL_REWARD_BUILDING_TARGET_BASE_SCALE = 0.35
LEVEL_REWARD_BUILDING_GRANT_BASE_SCALE = 0.10
CPS_TICK_INTERVAL_MS = 50
CPS_LOGIC_TICK_INTERVAL_MS = 250
CPS_DIRTY_FLUSH_INTERVAL_MS = 500
CPS_STATUS_HEARTBEAT_INTERVAL_MS = 1000
UI_DIALOG_PAD_X = 12
UI_DIALOG_PAD_Y = 12
UI_SECTION_GAP_Y = 8
UI_BUTTON_WIDTH_STANDARD = 12
QUICK_ACTION_BUTTON_WIDTH = 13
QUICK_ACTION_HINT_TEXT = "Shortcuts: Ctrl+S Save | Ctrl+, Settings | Ctrl+L Leaderboard | Esc Close Dialog"
QUICK_ACTION_ROW2_STACK_THRESHOLD_PX = 1120
MERCHANT_WAGER_HINT_TEXT = "Whole number only"
SHOP_SIDEBAR_EXPANDED_WIDTH = 320
SHOP_SIDEBAR_COLLAPSED_WIDTH = 54
UI_DIRTY_SECTION_ECONOMY_LIVE = 1 << 0
UI_DIRTY_SECTION_EVENT_VISUAL = 1 << 1
UI_DIRTY_SECTION_BANNER = 1 << 2
UI_DIRTY_SECTION_NOTIFICATIONS = 1 << 3
UI_DIRTY_SECTION_ALL = (
    UI_DIRTY_SECTION_ECONOMY_LIVE
    | UI_DIRTY_SECTION_EVENT_VISUAL
    | UI_DIRTY_SECTION_BANNER
    | UI_DIRTY_SECTION_NOTIFICATIONS
)
COOKIE_COUNTER_FAST_MIN_INTERVAL_SEC = 0.016
XP_BAR_REFRESH_MIN_INTERVAL_SEC = 0.05
XP_BAR_ANIMATION_INTERVAL_MS = 24
XP_BAR_SMOOTH_EASING = 0.11
XP_BAR_SMOOTH_MIN_STEP = 0.005
XP_BAR_SMOOTH_SNAP_DROP_THRESHOLD = 0.42
XP_BAR_SMOOTH_EPSILON = 0.001
XP_BAR_GAIN_BURST_DURATION_SEC = 0.38
XP_BAR_GAIN_BURST_MIN_DELTA = 0.00015
XP_BAR_GAIN_BURST_MIN_PIXELS = 8.0
XP_BAR_GAIN_BURST_MAX_PIXELS = 54.0
XP_BAR_GAIN_INDICATOR_ATTACK_PER_SEC = 9.0
XP_BAR_GAIN_INDICATOR_RELEASE_PER_SEC = 3.2
XP_BAR_GAIN_INDICATOR_CENTER_LERP_PER_SEC = 10.0
SAVE_BACKUP_MIN_INTERVAL_SEC = 45.0
PLAYTIME_COUNTER_REFRESH_MS = 1000
UI_PANEL_REFRESH_MIN_INTERVAL_SEC = 0.16
ui_panel_refresh_job = None
ui_last_panel_refresh_ts = 0.0
SAVE_DEBOUNCE_MS = 1600
scheduled_save_job = None
save_backup_last_ts = 0.0
ACHIEVEMENT_CHECK_MIN_INTERVAL_SEC = 0.22
achievement_check_job = None
last_achievement_check_ts = 0.0
click_ui_refresh_job = None
last_click_ui_refresh_ts = 0.0
last_click_panel_refresh_ts = 0.0
cookie_counter_fast_job = None
last_cookie_counter_fast_refresh_ts = 0.0
cps_logic_tick_job = None
cps_dirty_flush_job = None
cps_status_heartbeat_job = None
cps_ui_dirty = False
cps_ui_dirty_sections = UI_DIRTY_SECTION_ALL
cps_ui_force_panel_refresh = False
cps_ui_dirty_mark_count = 0
cps_tick_count = 0
cps_logic_tick_count = 0
cps_dirty_flush_count = 0
cps_dirty_flush_hit_count = 0
cps_dirty_flush_miss_count = 0
cps_status_heartbeat_count = 0
update_display_timed_logic_count = 0
update_display_light_count = 0
cps_tick_total_ms = 0.0
update_display_timed_logic_total_ms = 0.0
update_display_light_total_ms = 0.0
smoke_loop_exit_requested = False
smoke_loop_timeout_job = None
ui_health_summary_logged = False

update_display_value_cache = {}
update_display_var_set_count = 0
update_display_var_skip_count = 0
update_display_widget_set_count = 0
update_display_widget_skip_count = 0
update_display_signature_skip_count = 0
community_goal_banner_apply_count = 0
community_goal_banner_skip_count = 0
community_goal_fast_signature = None
active_event_visual_signature = None
active_event_visual_apply_count = 0
active_event_visual_skip_count = 0
max_notifications_queue_seen = 0
max_achievement_toast_queue_seen = 0
max_level_up_overlay_queue_seen = 0
max_effect_particles_seen = 0
max_floating_text_effects_seen = 0
last_xp_bar_refresh_ts = 0.0
last_click_burst_spawn_ts = 0.0
last_cookie_squish_spawn_ts = 0.0
last_floating_text_spawn_ts = 0.0
pending_floating_cookie_gain = 0
pending_floating_cookie_crit = False
pending_floating_origin = None
pending_floating_side_hint = 1
pending_floating_text_flush_job = None
click_rate_tracker = ClickRateTracker(window_sec=CLICK_RATE_SAMPLE_WINDOW_SEC)
passive_income_accumulator = PassiveIncomeAccumulator()

SFX_PRESETS = {
    "click": {
        "duration": 0.055,
        "segments": (
            {"start": 0.0, "end": 0.05, "f0": 1100.0, "f1": 730.0, "amp": 0.44, "wave": "triangle"},
            {"start": 0.0, "end": 0.04, "f0": 2050.0, "f1": 1450.0, "amp": 0.16, "wave": "sine"},
        ),
    },
    "crit": {
        "duration": 0.19,
        "segments": (
            {"start": 0.0, "end": 0.12, "f0": 620.0, "f1": 1040.0, "amp": 0.42, "wave": "sine"},
            {"start": 0.04, "end": 0.19, "f0": 1180.0, "f1": 1680.0, "amp": 0.32, "wave": "square"},
        ),
    },
    "buy": {
        "duration": 0.14,
        "segments": (
            {"start": 0.0, "end": 0.06, "f0": 420.0, "f1": 560.0, "amp": 0.38, "wave": "sine"},
            {"start": 0.06, "end": 0.14, "f0": 640.0, "f1": 920.0, "amp": 0.34, "wave": "triangle"},
        ),
    },
    "level_up": {
        "duration": 0.42,
        "segments": (
            {"start": 0.0, "end": 0.14, "f0": 440.0, "f1": 520.0, "amp": 0.30, "wave": "sine"},
            {"start": 0.14, "end": 0.28, "f0": 554.0, "f1": 658.0, "amp": 0.30, "wave": "sine"},
            {"start": 0.28, "end": 0.42, "f0": 698.0, "f1": 880.0, "amp": 0.32, "wave": "sine"},
        ),
    },
    "merchant_win": {
        "duration": 0.24,
        "segments": (
            {"start": 0.0, "end": 0.11, "f0": 460.0, "f1": 640.0, "amp": 0.32, "wave": "triangle"},
            {"start": 0.11, "end": 0.24, "f0": 760.0, "f1": 1080.0, "amp": 0.34, "wave": "sine"},
        ),
    },
    "merchant_lose": {
        "duration": 0.26,
        "segments": (
            {"start": 0.0, "end": 0.13, "f0": 520.0, "f1": 360.0, "amp": 0.30, "wave": "square"},
            {"start": 0.13, "end": 0.26, "f0": 340.0, "f1": 210.0, "amp": 0.34, "wave": "triangle"},
        ),
    },
    "achievement": {
        "duration": 0.22,
        "segments": (
            {"start": 0.0, "end": 0.10, "f0": 760.0, "f1": 980.0, "amp": 0.30, "wave": "sine"},
            {"start": 0.10, "end": 0.22, "f0": 980.0, "f1": 1320.0, "amp": 0.28, "wave": "sine"},
        ),
    },
    "event_crit_start": {
        "duration": 0.18,
        "segments": (
            {"start": 0.0, "end": 0.08, "f0": 420.0, "f1": 690.0, "amp": 0.30, "wave": "square"},
            {"start": 0.06, "end": 0.18, "f0": 690.0, "f1": 980.0, "amp": 0.27, "wave": "sine"},
        ),
    },
    "event_crit_end": {
        "duration": 0.18,
        "segments": (
            {"start": 0.0, "end": 0.08, "f0": 840.0, "f1": 580.0, "amp": 0.28, "wave": "square"},
            {"start": 0.08, "end": 0.18, "f0": 580.0, "f1": 410.0, "amp": 0.24, "wave": "triangle"},
        ),
    },
    "event_festival_start": {
        "duration": 0.22,
        "segments": (
            {"start": 0.0, "end": 0.10, "f0": 540.0, "f1": 760.0, "amp": 0.30, "wave": "triangle"},
            {"start": 0.10, "end": 0.22, "f0": 760.0, "f1": 1040.0, "amp": 0.28, "wave": "sine"},
        ),
    },
    "event_festival_end": {
        "duration": 0.2,
        "segments": (
            {"start": 0.0, "end": 0.11, "f0": 760.0, "f1": 560.0, "amp": 0.28, "wave": "triangle"},
            {"start": 0.11, "end": 0.2, "f0": 560.0, "f1": 460.0, "amp": 0.24, "wave": "sine"},
        ),
    },
    "event_blessing_start": {
        "duration": 0.22,
        "segments": (
            {"start": 0.0, "end": 0.11, "f0": 500.0, "f1": 680.0, "amp": 0.26, "wave": "sine"},
            {"start": 0.11, "end": 0.22, "f0": 680.0, "f1": 940.0, "amp": 0.28, "wave": "sine"},
        ),
    },
    "event_blessing_end": {
        "duration": 0.21,
        "segments": (
            {"start": 0.0, "end": 0.10, "f0": 740.0, "f1": 560.0, "amp": 0.26, "wave": "sine"},
            {"start": 0.10, "end": 0.21, "f0": 560.0, "f1": 430.0, "amp": 0.22, "wave": "triangle"},
        ),
    },
    "event_xp_start": {
        "duration": 0.2,
        "segments": (
            {"start": 0.0, "end": 0.09, "f0": 480.0, "f1": 700.0, "amp": 0.28, "wave": "triangle"},
            {"start": 0.09, "end": 0.2, "f0": 700.0, "f1": 980.0, "amp": 0.26, "wave": "sine"},
        ),
    },
    "event_xp_end": {
        "duration": 0.19,
        "segments": (
            {"start": 0.0, "end": 0.09, "f0": 820.0, "f1": 620.0, "amp": 0.26, "wave": "triangle"},
            {"start": 0.09, "end": 0.19, "f0": 620.0, "f1": 460.0, "amp": 0.24, "wave": "sine"},
        ),
    },
    "event_bad_luck_start": {
        "duration": 0.2,
        "segments": (
            {"start": 0.0, "end": 0.1, "f0": 580.0, "f1": 420.0, "amp": 0.30, "wave": "square"},
            {"start": 0.1, "end": 0.2, "f0": 420.0, "f1": 300.0, "amp": 0.27, "wave": "triangle"},
        ),
    },
    "event_bad_luck_end": {
        "duration": 0.18,
        "segments": (
            {"start": 0.0, "end": 0.08, "f0": 360.0, "f1": 520.0, "amp": 0.24, "wave": "triangle"},
            {"start": 0.08, "end": 0.18, "f0": 520.0, "f1": 760.0, "amp": 0.22, "wave": "sine"},
        ),
    },
}
SFX_COOLDOWNS = {
    "click": 0.035,
    "crit": 0.065,
    "buy": 0.04,
    "event_crit_start": 0.35,
    "event_crit_end": 0.35,
    "event_festival_start": 0.35,
    "event_festival_end": 0.35,
    "event_blessing_start": 0.35,
    "event_blessing_end": 0.35,
    "event_xp_start": 0.35,
    "event_xp_end": 0.35,
    "event_bad_luck_start": 0.35,
    "event_bad_luck_end": 0.35,
    "teleport": 0.25,
}

load_sfx_assets()

CRIT_CLICK_CHANCE = float(economy_engine.config.upgrades["crit_chance"].get("base", 0.07))
CRIT_CLICK_MULTIPLIER = float(economy_engine.config.upgrades["crit_power"].get("base", 2.0))
CLICK_UPGRADE_MULTIPLIER_STEP = float(economy_engine.config.raw["click"].get("upgrade_step", 1.18))
CLICK_UPGRADE_COST_MULTIPLIER = 1.0
CRIT_CHANCE_STEP = float(economy_engine.config.upgrades["crit_chance"].get("step", 0.005))
CRIT_CHANCE_CAP = float(economy_engine.config.upgrades["crit_chance"].get("cap", 0.35))
CRIT_POWER_STEP = float(economy_engine.config.upgrades["crit_power"].get("step", 0.1))
XP_BOOST_STEP = float(economy_engine.config.upgrades["xp_boost"].get("step", 0.06))
MERCHANT_WIN_CHANCE = float(economy_engine.config.raw.get("merchant", {}).get("win_chance", 0.47))
RANDOM_EVENT_MIN_DELAY_MS = 45 * 1000
RANDOM_EVENT_MAX_DELAY_MS = 120 * 1000
CRIT_FRENZY_DURATION_SEC = 15
FESTIVAL_DURATION_SEC = 60
NAGYAPA_BLESSING_DURATION_SEC = 60
XP_FRENZY_DURATION_SEC = 45
BAD_LUCK_PURCHASE_COUNT = 4
LEVEL_BURST_DURATION_SEC = 60
RIFT_OVERDRIVE_DURATION_SEC = 45
RIFT_OVERDRIVE_MULTIPLIER = 1.35
RIFT_EVENT_MIN_DELAY_MS = 70 * 1000
RIFT_EVENT_MAX_DELAY_MS = 140 * 1000
RIFT_REWARD_COOKIE_BASE_MIN = 700
RIFT_REWARD_COOKIE_LEVEL_SCALE = 0.14
RIFT_REWARD_COOKIE_ANCHOR_SCALE = 0.035
RIFT_REWARD_LOG_BUMP_SCALE = 0.10
RIFT_REWARD_LOG_BUMP_CAP = 0.25
RIFT_REWARD_SHARD_BASE_MIN = 2
RIFT_REWARD_SHARD_LOG_SCALE = 1.6
RIFT_REWARD_SHARD_LOG_CAP = 4.0
RIFT_REWARD_SHARD_BASE_MAX = 6
RIFT_EVENT_COOKIE_HARD_CAP_MULTIPLIER = 1.40
RIFT_EVENT_SHARD_HARD_CAP_EXTRA = 4
RIFT_TITHE_LOOT_COOKIE_MIN_RATIO = 0.15
RIFT_TITHE_LOOT_COOKIE_MAX_RATIO = 0.40
RIFT_TITHE_LOOT_SHARD_LOSS_MIN = 1
RIFT_TITHE_LOOT_SHARD_LOSS_MAX = 2
MOUSE_INVASION_MIN_LOSS_PCT = 0.08
MOUSE_INVASION_MAX_LOSS_PCT = 0.12
FESTIVAL_COST_MULTIPLIER = 0.5
BAD_LUCK_COST_MULTIPLIER = 1.5
NAGYAPA_BLESSING_GAIN_MULTIPLIER = 1.25
XP_FRENZY_GAIN_MULTIPLIER = 2.0
LEVEL_CLICK_BURST_MULTIPLIER = 1.50
LEVEL_CPS_BURST_MULTIPLIER = 1.25
MOMENTUM_MAX = 100.0
MOMENTUM_GAIN_PER_CLICK = 5.5
MOMENTUM_DECAY_PER_SEC = 12.5
MOMENTUM_DECAY_GRACE_SEC = 0.45
MOMENTUM_CLICK_BONUS_MAX = 0.70
MOMENTUM_PASSIVE_BONUS_MAX = 0.18
OFFLINE_EARNINGS_MULTIPLIER = 0.01
OFFLINE_SUMMARY_MODAL_MIN_SECONDS = 10 * 60
DAILY_REWARD_BASE_MINUTES = 3.0
DAILY_REWARD_MINUTES_STEP = 0.5
DAILY_REWARD_MAX_MINUTES = 6.0
DAILY_REWARD_MIN_COOKIES = 5_000
DAILY_REWARD_STARTUP_DELAY_MS = 2_100
if COOKIE_DEBUG:
    RANDOM_EVENT_MIN_DELAY_MS = 3 * 1000
    RANDOM_EVENT_MAX_DELAY_MS = 9 * 1000
    FESTIVAL_DURATION_SEC = 12
    NAGYAPA_BLESSING_DURATION_SEC = 12
    XP_FRENZY_DURATION_SEC = 12
    LEVEL_BURST_DURATION_SEC = 12
    RIFT_EVENT_MIN_DELAY_MS = 8 * 1000
    RIFT_EVENT_MAX_DELAY_MS = 18 * 1000
    RIFT_OVERDRIVE_DURATION_SEC = 16
    OFFLINE_SUMMARY_MODAL_MIN_SECONDS = 5
    logger.debug(
        "[DEBUG] Timers scaled for debug: merchant=%sms-%sms random=%sms-%sms",
        MERCHANT_MIN_DELAY_MS,
        MERCHANT_MAX_DELAY_MS,
        RANDOM_EVENT_MIN_DELAY_MS,
        RANDOM_EVENT_MAX_DELAY_MS,
    )
AUTO_UPDATE_MANIFEST_URL = os.getenv(
    "COOKIE_UPDATE_MANIFEST_URL",
    "https://github.com/Armi1014/KukiKlikker-Releases/releases/latest/download/update_manifest.json",
).strip()
AUTO_UPDATE_RELEASES_URL = os.getenv(
    "COOKIE_UPDATE_RELEASES_URL",
    "https://github.com/Armi1014/KukiKlikker-Releases/releases",
).strip()
AUTO_UPDATE_ENABLED = (
    bool(AUTO_UPDATE_MANIFEST_URL)
    and os.getenv("COOKIE_UPDATE_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}
)
AUTO_UPDATE_FORCE_ON_STARTUP = (
    AUTO_UPDATE_ENABLED
    and os.getenv("COOKIE_UPDATE_FORCE_ON_STARTUP", "0").strip().lower() in {"1", "true", "yes", "on"}
)
try:
    AUTO_UPDATE_FORCE_WARN_DELAY_MS = max(
        0,
        int(os.getenv("COOKIE_UPDATE_FORCE_WARN_DELAY_MS", "3000").strip()),
    )
except Exception:
    AUTO_UPDATE_FORCE_WARN_DELAY_MS = 3000
try:
    AUTO_UPDATE_FORCE_MAX_ATTEMPTS = max(
        1,
        int(os.getenv("COOKIE_UPDATE_FORCE_MAX_ATTEMPTS", "3").strip()),
    )
except Exception:
    AUTO_UPDATE_FORCE_MAX_ATTEMPTS = 3
try:
    AUTO_UPDATE_FORCE_RETRY_COOLDOWN_SEC = max(
        60,
        int(os.getenv("COOKIE_UPDATE_FORCE_RETRY_COOLDOWN_SEC", "1800").strip()),
    )
except Exception:
    AUTO_UPDATE_FORCE_RETRY_COOLDOWN_SEC = 1800
try:
    AUTO_UPDATE_STARTUP_DELAY_MS = max(
        0,
        int(os.getenv("COOKIE_UPDATE_STARTUP_DELAY_MS", "9000").strip()),
    )
except Exception:
    AUTO_UPDATE_STARTUP_DELAY_MS = 9000
try:
    AUTO_UPDATE_MIN_CHECK_INTERVAL_SEC = max(
        15,
        int(os.getenv("COOKIE_UPDATE_MIN_CHECK_INTERVAL_SEC", "300").strip()),
    )
except Exception:
    AUTO_UPDATE_MIN_CHECK_INTERVAL_SEC = 300
try:
    AUTO_UPDATE_IN_GAME_CHECK_INTERVAL_SEC = max(
        300,
        int(os.getenv("COOKIE_UPDATE_IN_GAME_CHECK_INTERVAL_SEC", "1800").strip()),
    )
except Exception:
    AUTO_UPDATE_IN_GAME_CHECK_INTERVAL_SEC = 1800
try:
    AUTO_UPDATE_RATE_LIMIT_BACKOFF_SEC = max(
        int(AUTO_UPDATE_IN_GAME_CHECK_INTERVAL_SEC),
        int(os.getenv("COOKIE_UPDATE_RATE_LIMIT_BACKOFF_SEC", "3600").strip()),
    )
except Exception:
    AUTO_UPDATE_RATE_LIMIT_BACKOFF_SEC = max(3600, int(AUTO_UPDATE_IN_GAME_CHECK_INTERVAL_SEC))
try:
    AUTO_UPDATE_CHECK_TIMEOUT_SEC = max(
        4,
        int(os.getenv("COOKIE_UPDATE_CHECK_TIMEOUT_SEC", "10").strip()),
    )
except Exception:
    AUTO_UPDATE_CHECK_TIMEOUT_SEC = 10
try:
    AUTO_UPDATE_DOWNLOAD_TIMEOUT_SEC = max(
        10,
        int(os.getenv("COOKIE_UPDATE_DOWNLOAD_TIMEOUT_SEC", "60").strip()),
    )
except Exception:
    AUTO_UPDATE_DOWNLOAD_TIMEOUT_SEC = 60
try:
    AUTO_UPDATE_MAX_FILE_BYTES = max(
        20 * 1024 * 1024,
        int(os.getenv("COOKIE_UPDATE_MAX_FILE_BYTES", str(900 * 1024 * 1024)).strip()),
    )
except Exception:
    AUTO_UPDATE_MAX_FILE_BYTES = 900 * 1024 * 1024
AUTO_UPDATE_DOWNLOAD_CHUNK_BYTES = 256 * 1024
EVENT_WEIGHTS = {
    "crit_frenzy": 1,
    "festival_time": 2,
    "mouse_invasion": 1,
    "bad_luck": 1,
    "gamble": 2,
    "nagyapa_blessing": 1,
    "xp_frenzy": 2,
}
GAMBLING_THEME_REQUIRED_SONG = "euro"
GAMBLING_THEME_REQUIRED_SKIN = "gambling"
GAMBLING_THEME_REQUIRED_BACKGROUND = "gambling"
GAMBLING_THEME_EVENT_WEIGHT_MULTIPLIER = 5
PLAYFAB_REQUEST_TIMEOUT_SEC = 10
PLAYFAB_LEADERBOARD_MAX_RESULTS = 100
PLAYFAB_STAT_INT_MIN = -2_147_483_648
PLAYFAB_STAT_INT_MAX = 2_147_483_647
PLAYFAB_SCORE_SPLIT_BASE = PLAYFAB_STAT_INT_MAX + 1
PLAYFAB_AUTO_SYNC_INTERVAL_MS = 30 * 1000
PLAYFAB_AUTO_SYNC_INITIAL_DELAY_MS = 3000
PLAYFAB_TOP_RESULTS = 100
PLAYFAB_AROUND_RESULTS = 7
PLAYFAB_AUX_STAT_SCAN_RESULTS = 100
PLAYFAB_LIVE_PRESENCE_MIN_WINDOW_SEC = 60
PLAYFAB_LIVE_PRESENCE_MAX_WINDOW_SEC = 300
PLAYFAB_CLOUD_SAVE_KEY = f"{APP_ID}SaveV2"
PLAYFAB_CLOUD_SAVE_KEYS = (PLAYFAB_CLOUD_SAVE_KEY, LEGACY_CLOUD_SAVE_KEY)
PLAYFAB_CLOUD_MIN_UPLOAD_INTERVAL_SEC = 20
PLAYFAB_FIRST_BILLION_TARGET = 1_000_000_000
PLAYFAB_FIRST_BILLION_TITLE = "Mercédeszes Cigány"
PLAYFAB_PRESTIGE_MARATHON_EVENT_NAME = "Prestige Marathon"
PLAYFAB_PRESTIGE_MARATHON_TARGET_RESETS = 70
PLAYFAB_PRESTIGE_MARATHON_TITLE = "Prestízs Bajnok"
PLAYFAB_PRESTIGE_MARATHON_DURATION_SEC = 7 * 24 * 60 * 60
PLAYFAB_PRESTIGE_MARATHON_EXPECTED_PACE = "about 10 resets/player/week average"
try:
    PLAYFAB_PRESTIGE_MARATHON_START_TS = int(
        os.getenv("PLAYFAB_PRESTIGE_MARATHON_START_TS", "1771459200").strip()
    )
except Exception:
    PLAYFAB_PRESTIGE_MARATHON_START_TS = 1771459200
PLAYFAB_GOAL_CLOUDSCRIPT_FUNCTION = (
    os.getenv("PLAYFAB_GOAL_CLOUDSCRIPT_FUNCTION", "CookieClaimFirstBillion").strip()
)
PLAYFAB_GOAL_ADMIN_FUNCTION = (
    os.getenv("PLAYFAB_GOAL_ADMIN_FUNCTION", "CookieFirstBillionAdmin").strip()
)
PLAYFAB_GOAL_ADMIN_TOKEN = os.getenv("PLAYFAB_GOAL_ADMIN_TOKEN", "").strip()
PLAYFAB_GOAL_REQUIRE_AUTHORITATIVE = (
    os.getenv("PLAYFAB_GOAL_REQUIRE_AUTHORITATIVE", "1").strip().lower()
    in {"1", "true", "yes", "on"}
)
PLAYFAB_GOAL_ADMIN_TOOLS_ENABLED = (
    os.getenv("PLAYFAB_GOAL_ADMIN_TOOLS_ENABLED", "1").strip().lower()
    not in {"0", "false", "no", "off"}
)
PRESTIGE_SHOP_UPGRADES = {
    "offline_multiplier": {
        "name": "Offline Earnings",
        "desc": "Earn more while offline: +2% offline earnings per level",
        "kind": "multiplier",
        "step": 0.02,
        "base_cost": 2,
        "cost_step": 1,
        "cost_step_every": 2,
        "max_level": 20,
        "icon": "🌙",
    },
    "upgrade_level_cap": {
        "name": "Level Cap Boost",
        "desc": "Raise max level for Click, Crit, and XP upgrades by +2 per level",
        "kind": "level_cap_bonus",
        "cap_step": 2,
        "base_cost": 3,
        "cost_step": 2,
        "cost_step_every": 2,
        "max_level": 15,
        "icon": "📈",
    },
    "xp_boost_prestige": {
        "name": "XP Training",
        "desc": "Gain +5% more XP per level",
        "kind": "multiplier",
        "step": 0.05,
        "base_cost": 2,
        "cost_step": 1,
        "cost_step_every": 2,
        "max_level": 20,
        "icon": "📘",
    },
    "global_discount": {
        "name": "Price Cutter",
        "desc": "Buildings and upgrades cost 1% less per level",
        "kind": "discount",
        "step": 0.01,
        "base_cost": 2,
        "cost_step": 1,
        "cost_step_every": 2,
        "max_level": 30,
        "icon": "🏷️",
    },
    "prestige_gain_bonus": {
        "name": "Prestige Boost",
        "desc": "Gain +5% more PPs whenever you reset",
        "kind": "multiplier",
        "step": 0.05,
        "base_cost": 3,
        "cost_step": 1,
        "cost_step_every": 2,
        "max_level": 20,
        "icon": "🪙",
    },
    "friendship_upgrade": {
        "name": "Friendship Upgrade",
        "desc": "Increase Merchant win chance by +1% per level (up to 55%)",
        "kind": "merchant_winrate",
        "step": 0.01,
        "max_chance": 0.55,
        "base_cost": 2,
        "cost_step": 1,
        "cost_step_every": 2,
        "max_level": 8,
        "icon": "🤝",
    },
}

CHRONO_SHOP_UPGRADES = {
    "shard_magnet": {
        "name": "Shard Magnet",
        "desc": "Gain +22% Chrono Shards from Rift Events per level.",
        "kind": "multiplier",
        "step": 0.22,
        "base_cost": 4,
        "growth": 1.65,
        "max_level": 10,
        "icon": "🧲",
    },
    "rift_forge": {
        "name": "Rift Forge",
        "desc": "Paradox Dimension passive CPS +9% per level.",
        "kind": "multiplier",
        "step": 0.09,
        "base_cost": 6,
        "growth": 1.80,
        "max_level": 8,
        "icon": "🏭",
    },
    "phase_tapper": {
        "name": "Phase Tapper",
        "desc": "Paradox Dimension click value +11% per level.",
        "kind": "multiplier",
        "step": 0.11,
        "base_cost": 6,
        "growth": 1.80,
        "max_level": 8,
        "icon": "🖱️",
    },
    "anomaly_brain": {
        "name": "Anomaly Brain",
        "desc": "Paradox Dimension XP gain +7% per level.",
        "kind": "multiplier",
        "step": 0.07,
        "base_cost": 7,
        "growth": 1.85,
        "max_level": 8,
        "icon": "🧠",
    },
    "rift_beacon": {
        "name": "Rift Beacon",
        "desc": "Rift Event cooldown -8% per level.",
        "kind": "cooldown_reduction",
        "step": 0.08,
        "base_cost": 10,
        "growth": 2.00,
        "max_level": 6,
        "icon": "📡",
    },
}

THEME_PARTICLE_COLORS = {
    "white": ["#c7d2fe", "#bfdbfe", "#a7f3d0"],
    "lightblue": ["#93c5fd", "#bfdbfe", "#e0f2fe"],
    "lightgreen": ["#86efac", "#bbf7d0", "#dcfce7"],
    "lightyellow": ["#fde68a", "#fef3c7", "#fde68a"],
    "badpiggies": ["#84cc16", "#a3e635", "#bef264"],
    "nagyapazaszlo": ["#ef4444", "#f8fafc", "#22c55e"],
    "lakatos": ["#f59e0b", "#fcd34d", "#fb923c"],
    "kerszkolbaszt": ["#f59e0b", "#f97316", "#fbbf24"],
}

PARADOX_VFX_PALETTES = {
    "ambient_particles": ["#e9d5ff", "#d8b4fe", "#c4b5fd", "#8b5cf6"],
    "festival_confetti": [
        ["#f3e8ff", "#d8b4fe", "#a78bfa", "#7c3aed"],
        ["#ddd6fe", "#c4b5fd", "#8b5cf6", "#6d28d9"],
        ["#ede9fe", "#c084fc", "#a855f7", "#7e22ce"],
        ["#f5d0fe", "#e879f9", "#c026d3", "#86198f"],
    ],
    "xp_streaks": [
        ["#ede9fe", "#d8b4fe", "#a78bfa", "#7c3aed"],
        ["#f5d0fe", "#e879f9", "#c026d3", "#86198f"],
    ],
    "click_crit_burst": [
        ["#faf5ff", "#e9d5ff", "#c4b5fd", "#8b5cf6"],
        ["#f5d0fe", "#e879f9", "#c084fc", "#7e22ce"],
    ],
    "click_crumb_burst": [
        ["#f5f3ff", "#ede9fe", "#ddd6fe", "#a78bfa"],
        ["#ede9fe", "#ddd6fe", "#c4b5fd", "#8b5cf6"],
        ["#f3e8ff", "#d8b4fe", "#c084fc", "#7c3aed"],
    ],
    "click_chip_burst": [
        ["#a78bfa", "#8b5cf6", "#6d28d9", "#4c1d95"],
        ["#c4b5fd", "#a78bfa", "#7c3aed", "#581c87"],
    ],
    "click_crit_ring": ["#f5d0fe", "#e879f9", "#c084fc", "#a855f7", "#7e22ce", "#581c87"],
    "click_normal_ring": ["#ede9fe", "#ddd6fe", "#c4b5fd", "#a78bfa", "#8b5cf6", "#6d28d9"],
    "click_crit_sparks": ["#f3e8ff", "#e9d5ff", "#c4b5fd", "#8b5cf6"],
    "floating_crit_text": ["#faf5ff", "#f5d0fe", "#e879f9", "#c084fc", "#a855f7"],
    "floating_crit_shadow": ["#312e81", "#1e1b4b", "#111827", "#1e1b4b", "#111827"],
    "floating_normal_text": ["#f5f3ff", "#ede9fe", "#ddd6fe", "#c4b5fd", "#a78bfa"],
    "floating_normal_shadow": ["#4c1d95", "#3b0764", "#1e1b4b", "#111827", "#0f172a"],
    "floating_badge": ["#f5d0fe", "#e879f9", "#c084fc", "#a855f7"],
    "floating_badge_shadow": ["#4a044e", "#701a75", "#581c87", "#3b0764"],
    "floating_crit_shock": ["#f5d0fe", "#e879f9", "#c084fc", "#7e22ce"],
    "cookie_squish_shadow": ["#7e22ce", "#6b21a8", "#581c87", "#4c1d95", "#3b0764"],
    "cookie_squish_halo": ["#e9d5ff", "#d8b4fe", "#c084fc", "#a855f7", "#7e22ce"],
    "crit_flash_ring": ["#f5d0fe", "#e879f9", "#c084fc", "#a855f7", "#7e22ce"],
    "crit_flash_text": ["#faf5ff", "#f5d0fe", "#e879f9", "#c084fc"],
    "crit_flash_shadow": ["#4a044e", "#701a75", "#581c87", "#3b0764"],
    "event_crit_corner": ["#581c87", "#c026d3"],
    "event_festival_text": ["#e9d5ff", "#c084fc"],
    "event_festival_shadow": ["#3b0764", "#581c87"],
    "event_bad_luck_strip": ["#1e1b4b", "#312e81"],
    "event_bad_luck_heart": ["#f5d0fe", "#e879f9"],
    "event_bad_luck_heart_shadow": ["#3b0764", "#4c1d95"],
    "event_blessing_outer": ["#6d28d9", "#c084fc"],
    "event_blessing_inner": ["#ddd6fe", "#f5d0fe"],
}

# Achievement data - Easy to add new ones!
ACHIEVEMENTS = {
    "first_click": {"name": "First Click", "description": "Click the cookie once", "icon": "🍪"},
    "hundred_clicks": {"name": "Century", "description": "Reach 100 cookies", "icon": "💯"},
    "thousand_clicks": {"name": "Millionaire", "description": "Reach 1000 cookies", "icon": "💰"},
    "ten_thousand_clicks": {"name": "Rich!", "description": "Reach 10000 cookies", "icon": "🤑"},
    "hundred_thousand_clicks": {"name": "Cookie Bank", "description": "Reach 100,000 cookies", "icon": "🏦"},
    "million_clicks": {"name": "Cookie Tycoon", "description": "Reach 1,000,000 cookies", "icon": "👑"},
    "ten_million_clicks": {"name": "Cookie Empire", "description": "Reach 10,000,000 cookies", "icon": "🏛️"},
    "billion_clicks": {"name": "Billionaire Baker", "description": "Reach 1,000,000,000 cookies", "icon": "🌍"},
    "first_upgrade": {"name": "Power Up!", "description": "Buy your first upgrade", "icon": "⚡"},
    "upgrade_junkie": {"name": "Upgrade Junkie", "description": "Buy 10 total upgrade levels", "icon": "🔧"},
    "upgrade_engineer": {"name": "Upgrade Engineer", "description": "Buy 50 total upgrade levels", "icon": "🧪"},
    "click_specialist": {"name": "Click Specialist", "description": "Reach Click Power level 10", "icon": "🖱️"},
    "crit_hunter": {"name": "Crit Hunter", "description": "Reach Crit Chance level 10", "icon": "🎯"},
    "crit_master": {"name": "Crit Master", "description": "Reach Crit Power level 10", "icon": "💥"},
    "xp_runner": {"name": "XP Runner", "description": "Reach XP Boost level 10", "icon": "📘"},
    "level_10": {"name": "Level 10", "description": "Reach level 10", "icon": "⭐"},
    "level_25": {"name": "Level 25", "description": "Reach level 25", "icon": "🌟"},
    "level_50": {"name": "Level 50", "description": "Reach level 50", "icon": "✨"},
    "level_75": {"name": "Level 75", "description": "Reach level 75", "icon": "🌠"},
    "level_100": {"name": "Level 100", "description": "Reach level 100", "icon": "👑"},
    "builder_25": {"name": "Builder I", "description": "Own 25 total buildings", "icon": "🧱"},
    "builder_100": {"name": "Builder II", "description": "Own 100 total buildings", "icon": "🏗️"},
    "builder_300": {"name": "Builder III", "description": "Own 300 total buildings", "icon": "🏙️"},
    "builder_600": {"name": "Builder IV", "description": "Own 600 total buildings", "icon": "🌆"},
    "first_reactor": {"name": "Meltdown Manager", "description": "Own a Nuclear Cookie Reactor", "icon": "☢️"},
    "first_time_lab": {"name": "Time Architect", "description": "Own a Time Lab", "icon": "⏳"},
    "first_prestige": {"name": "Reborn", "description": "Prestige at least once", "icon": "🌀"},
    "prestige_10": {"name": "Prestige Grinder", "description": "Reach 10 PPs", "icon": "🪙"},
    "prestige_50": {"name": "Prestige Lord", "description": "Reach 50 PPs", "icon": "💎"},
    "prestige_100": {"name": "Prestige Sage", "description": "Reach 100 PPs", "icon": "🔱"},
    "cps_1000": {"name": "Production Line", "description": "Reach 1,000 cookies per second", "icon": "⚙️"},
    "cps_10000": {"name": "Industrial Scale", "description": "Reach 10,000 cookies per second", "icon": "🏭"},
    "cps_100000": {"name": "Mega Factory", "description": "Reach 100,000 cookies per second", "icon": "🚀"},
    "upgrade_architect": {"name": "Upgrade Architect", "description": "Buy 100 total upgrade levels", "icon": "🧠"},
    "buy_all_songs": {"name": "Music Lover", "description": "Buy all songs", "icon": "🎵"},
    "buy_all_skins": {"name": "Fashion Enthusiast", "description": "Buy all cookie skins", "icon": "🎨"},
    "buy_all_backgrounds": {"name": "Decorator", "description": "Buy all backgrounds", "icon": "🏠"},
    "collection_master": {"name": "Collection Master", "description": "Own every song, skin, and background", "icon": "🗂️"},
    "definitely_not_autoclicker": {
        "name": "Definitely Not an AutoClicker",
        "description": "Click faster than 20 clicks per second",
        "icon": "🤖",
        "hidden": True,
    },
    "wrong_button": {"name": "Wrong Button", "description": "Right-click the cookie once", "icon": "🖱️"},
    "nagyapa": {"name": "Nagyapa??", "description": "Lépj nagyapa nyomdokaiba!", "icon": "👴"},
}

BUILDER_ACHIEVEMENT_MILESTONES = (
    (25, "builder_25"),
    (100, "builder_100"),
    (300, "builder_300"),
    (600, "builder_600"),
)

# Quests are intentionally disabled.
QUESTS = {}

PRESTIGE_MILESTONES = [
    {
        "id": "prestige_milestone_1",
        "name": "First Rebirth",
        "target_resets": 1,
        "xp_reward": 150,
        "prestige_points_reward": 1,
    },
    {
        "id": "prestige_milestone_3",
        "name": "Steady Climber",
        "target_resets": 3,
        "xp_reward": 260,
        "prestige_points_reward": 2,
    },
    {
        "id": "prestige_milestone_5",
        "name": "Cycle Runner",
        "target_resets": 5,
        "xp_reward": 380,
        "prestige_points_reward": 3,
    },
    {
        "id": "prestige_milestone_10",
        "name": "Ascension Veteran",
        "target_resets": 10,
        "xp_reward": 620,
        "prestige_points_reward": 5,
    },
    {
        "id": "prestige_milestone_20",
        "name": "Infinite Baker",
        "target_resets": 20,
        "xp_reward": 980,
        "prestige_points_reward": 8,
    },
]
PRESTIGE_MILESTONE_IDS = {str(item.get("id", "")).strip() for item in PRESTIGE_MILESTONES}

unlocked_achievements = set()
completed_quests = set()
claimed_prestige_milestones = set()
active_quests = {}
quest_completion_counts = {}

stats_cookies_var = tk.StringVar(value="0 cookies")
stats_click_value_var = tk.StringVar(value="Click value: x1")
stats_cps_var = tk.StringVar(value="Cookies per second: 0")
stats_playtime_var = tk.StringVar(value="Playtime: 0s")
stats_buildings_var = tk.StringVar(value="Buildings: 0")
stats_dimension_var = tk.StringVar(value="Dimension: Default Dimension")
stats_shards_var = tk.StringVar(value="Chrono Shards: 0")
stats_live_players_var = tk.StringVar(value="LIVE: --")
stats_upgrade_hint_var = tk.StringVar(value="Earn cookies to buy your first upgrade.")
stats_upgrade_hint_label = None
stats_playtime_label = None
stats_buildings_label = None
stats_dimension_label = None
stats_shards_label = None
stats_live_players_label = None
momentum_status_var = tk.StringVar(value="+0% click | +0% passive")
momentum_meter_canvas = None
momentum_meter_fill_id = None
momentum_meter_label_id = None
active_event_counter_var = tk.StringVar(value="Active Event: none")
active_event_counter_label = None
active_event_counter_icon_label = None
activity_ticker_var = tk.StringVar(value="No activity yet.")
activity_ticker_row = None
activity_ticker_label = None
activity_ticker_toggle_button = None
save_status_var = tk.StringVar(value="Save: not yet")
save_status_label = None
save_status_state = "idle"
save_status_last_success_ts = 0.0
save_status_last_error = ""

top_cards_row = tk.Frame(left_panel, bg=left_panel.cget("bg"), borderwidth=0, highlightthickness=0)
top_cards_row.pack(fill=tk.X, padx=0, pady=0)
top_cards_row.grid_columnconfigure(0, weight=1, uniform="top_cards")
top_cards_row.grid_columnconfigure(1, weight=1, uniform="top_cards")
top_cards_row.grid_rowconfigure(0, weight=0)
top_cards_row.grid_rowconfigure(1, weight=0)

stats_card = tk.Frame(
    top_cards_row,
    bg=UI_CARD,
    relief=tk.GROOVE,
    borderwidth=1,
    highlightthickness=1,
    highlightbackground=UI_BORDER
)
stats_card.grid(row=0, column=0, sticky="nsew", padx=(8, 4), pady=(8, 0))

stats_title = tk.Label(stats_card, text="Game Stats", font=("Segoe UI", 10, "bold"), bg=UI_CARD, fg=UI_TEXT_PRIMARY)
stats_title.pack_forget()

stats_cookies_label = tk.Label(
    stats_card,
    textvariable=stats_cookies_var,
    font=("Segoe UI", 19, "bold"),
    fg=UI_ACCENT,
    bg=UI_CARD,
    justify=tk.LEFT,
    anchor="w",
)
stats_cookies_label.pack(anchor="w", padx=10)

stats_click_value_label = tk.Label(
    stats_card,
    textvariable=stats_click_value_var,
    font=("Segoe UI", 10),
    fg=UI_TEXT_MUTED,
    bg=UI_CARD
)
stats_click_value_label.pack(anchor="w", padx=10, pady=(2, 0))

stats_cps_label = tk.Label(
    stats_card,
    textvariable=stats_cps_var,
    font=("Segoe UI", 10),
    fg=UI_TEXT_MUTED,
    bg=UI_CARD
)
stats_cps_label.pack(anchor="w", padx=10, pady=(1, 0))

stats_playtime_label = tk.Label(
    stats_card,
    textvariable=stats_playtime_var,
    font=("Segoe UI", 10),
    fg=UI_TEXT_MUTED,
    bg=UI_CARD
)
stats_playtime_label.pack(anchor="w", padx=10, pady=(1, 0))

stats_buildings_label = tk.Label(
    stats_card,
    textvariable=stats_buildings_var,
    font=("Segoe UI", 10),
    fg=UI_TEXT_MUTED,
    bg=UI_CARD
)
stats_buildings_label.pack(anchor="w", padx=10, pady=(1, 0))

stats_dimension_label = tk.Label(
    stats_card,
    textvariable=stats_dimension_var,
    font=("Segoe UI", 10, "bold"),
    fg="#1e3a8a",
    bg=UI_CARD,
)
stats_dimension_label.pack(anchor="w", padx=10, pady=(1, 0))

stats_shards_label = tk.Label(
    stats_card,
    textvariable=stats_shards_var,
    font=("Segoe UI", 10, "bold"),
    fg="#7e22ce",
    bg=UI_CARD,
)
stats_shards_label.pack_forget()

stats_live_players_label = tk.Label(
    stats_card,
    textvariable=stats_live_players_var,
    font=("Segoe UI", 10, "bold"),
    fg="#16a34a",
    bg=UI_CARD,
)
stats_live_players_label.pack(anchor="w", padx=10, pady=(2, 0))

stats_upgrade_hint_label = tk.Label(
    stats_card,
    textvariable=stats_upgrade_hint_var,
    font=("Segoe UI", 9),
    fg=UI_TEXT_MUTED,
    bg=UI_CARD
)
stats_upgrade_hint_label.pack_forget()

click_power_card = tk.Frame(
    top_cards_row,
    bg=UI_CARD,
    relief=tk.FLAT,
    borderwidth=0,
    highlightthickness=1,
    highlightbackground=UI_BORDER,
)
click_power_card.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=8, pady=(4, 0))
click_power_card.configure(height=58)
click_power_card.grid_propagate(False)

click_power_header = tk.Frame(click_power_card, bg=UI_CARD)
click_power_header.pack(fill=tk.X, padx=10, pady=(6, 4))

click_power_title = tk.Label(
    click_power_header,
    text="Momentum",
    font=("Segoe UI", 9, "bold"),
    fg=UI_TEXT_PRIMARY,
    bg=UI_CARD,
)
click_power_title.pack(side=tk.LEFT)

click_power_status_label = tk.Label(
    click_power_header,
    textvariable=momentum_status_var,
    font=("Segoe UI", 9, "bold"),
    fg="#1d4ed8",
    bg=UI_CARD,
    anchor="w",
)
click_power_status_label.pack(side=tk.LEFT, padx=(8, 0))

momentum_meter_canvas = tk.Canvas(
    click_power_card,
    height=12,
    bg="#1e293b",
    highlightthickness=1,
    highlightbackground="#334155",
    relief=tk.FLAT,
    borderwidth=0,
)
momentum_meter_canvas.pack(fill=tk.X, padx=10, pady=(0, 6))
momentum_meter_fill_id = momentum_meter_canvas.create_rectangle(1, 1, 1, 11, fill="#38bdf8", outline="")
momentum_meter_label_id = momentum_meter_canvas.create_text(
    6,
    6,
    text="0%",
    anchor="w",
    fill="#f8fafc",
    font=("Segoe UI", 7, "bold"),
)
momentum_meter_canvas.bind("<Configure>", lambda _event: refresh_click_power_card(), add="+")


quick_actions_row2_compact_mode = None
compact_ui_layout_signature = None
shop_sidebar_layout_signature = None


def _apply_quick_actions_responsive_layout(host_width=None):
    global quick_actions_row2_compact_mode
    row_two = globals().get("actions_row_2")
    if row_two is None:
        return

    row2_layout = [
        (globals().get("achievement_button"), (0, 3)),
        (globals().get("credits_button"), (0, 3)),
        (globals().get("event_button"), (0, 3)),
        (globals().get("dimensions_button"), (0, 3)),
        (globals().get("prestige_frame"), (0, 0)),
    ]
    if any(widget is None for widget, _padx in row2_layout):
        return

    if host_width is None:
        try:
            host_width = int(left_panel.winfo_width())
        except Exception:
            host_width = int(root.winfo_width())
    compact_mode = int(host_width) < int(QUICK_ACTION_ROW2_STACK_THRESHOLD_PX)
    if quick_actions_row2_compact_mode is compact_mode:
        return
    quick_actions_row2_compact_mode = compact_mode

    if compact_mode:
        try:
            row_two.pack_configure(fill=tk.X, anchor="w", padx=8, pady=(2, 2))
        except Exception:
            pass
        for widget, _padx in row2_layout:
            try:
                widget.pack_configure(side=tk.TOP, anchor="w", fill=tk.X, padx=(0, 0), pady=(0, 3))
            except Exception:
                pass
    else:
        try:
            row_two.pack_configure(fill=tk.NONE, anchor="w", padx=8, pady=1)
        except Exception:
            pass
        for widget, wide_padx in row2_layout:
            try:
                widget.pack_configure(side=tk.LEFT, anchor="center", fill=tk.NONE, padx=wide_padx, pady=(0, 0))
            except Exception:
                pass


def _activity_ticker_text_from_line(raw_line):
    text = " ".join(str(raw_line or "").split())
    if not text:
        return "No activity yet."
    if len(text) > 118:
        return f"{text[:115].rstrip()}..."
    return text


def _update_activity_ticker_from_notifications(latest_line=None):
    if activity_ticker_var is None:
        return
    line = latest_line
    if line is None:
        try:
            line = notifications[-1] if notifications else ""
        except Exception:
            line = ""
    ticker_text = _activity_ticker_text_from_line(line)
    try:
        if str(activity_ticker_var.get()) != str(ticker_text):
            activity_ticker_var.set(str(ticker_text))
    except Exception:
        pass


def _apply_compact_ui_layout(force=False):
    global compact_ui_layout_signature, compact_activity_expanded
    signature = (bool(compact_ui_enabled), bool(compact_activity_expanded))
    if not force and signature == compact_ui_layout_signature:
        return
    compact_ui_layout_signature = signature

    if compact_ui_enabled:
        if stats_cookies_label is not None:
            try:
                stats_cookies_label.config(font=("Segoe UI", 16, "bold"))
                stats_cookies_label.pack_configure(anchor="w", padx=8, pady=(0, 1))
            except Exception:
                pass
        for compact_label in (stats_click_value_label, stats_cps_label, stats_playtime_label):
            if compact_label is None:
                continue
            try:
                compact_label.config(font=("Segoe UI", 9))
                compact_label.pack_configure(anchor="w", padx=8, pady=(0, 0))
            except Exception:
                pass

        for hidden_label in (
            stats_buildings_label,
            stats_dimension_label,
            stats_shards_label,
            stats_live_players_label,
            stats_upgrade_hint_label,
        ):
            if hidden_label is None:
                continue
            try:
                if hidden_label.winfo_manager():
                    hidden_label.pack_forget()
            except Exception:
                pass

        _update_activity_ticker_from_notifications()
        if activity_ticker_row is not None:
            try:
                if not activity_ticker_row.winfo_manager():
                    activity_ticker_row.pack(fill=tk.X, padx=8, pady=(0, 6))
            except Exception:
                pass
        if activity_ticker_toggle_button is not None:
            try:
                activity_ticker_toggle_button.config(text=("Collapse" if compact_activity_expanded else "Expand"))
            except Exception:
                pass
        if notifications_body is not None:
            try:
                if compact_activity_expanded:
                    if not notifications_body.winfo_manager():
                        notifications_body.pack(fill=tk.X, padx=8, pady=(0, 8))
                    _render_notifications_text(force_rebuild=True)
                elif notifications_body.winfo_manager():
                    notifications_body.pack_forget()
            except Exception:
                pass
    else:
        compact_activity_expanded = False
        if stats_cookies_label is not None:
            try:
                stats_cookies_label.config(font=("Segoe UI", 19, "bold"))
                stats_cookies_label.pack_configure(anchor="w", padx=10, pady=(0, 0))
            except Exception:
                pass
        for normal_label in (stats_click_value_label, stats_cps_label, stats_playtime_label):
            if normal_label is None:
                continue
            try:
                normal_label.config(font=("Segoe UI", 10))
                normal_label.pack_configure(anchor="w", padx=10)
            except Exception:
                pass
        if stats_buildings_label is not None and not stats_buildings_label.winfo_manager():
            try:
                stats_buildings_label.pack(anchor="w", padx=10, pady=(1, 0))
            except Exception:
                pass
        if stats_dimension_label is not None and not stats_dimension_label.winfo_manager():
            try:
                stats_dimension_label.pack(anchor="w", padx=10, pady=(1, 0))
            except Exception:
                pass
        if stats_live_players_label is not None and not stats_live_players_label.winfo_manager():
            try:
                stats_live_players_label.pack(anchor="w", padx=10, pady=(2, 0))
            except Exception:
                pass
        if stats_shards_label is not None:
            try:
                if _should_show_chrono_ui():
                    if not stats_shards_label.winfo_manager():
                        stats_shards_label.pack(anchor="w", padx=10, pady=(1, 0), before=stats_live_players_label)
                elif stats_shards_label.winfo_manager():
                    stats_shards_label.pack_forget()
            except Exception:
                pass

        if activity_ticker_row is not None:
            try:
                if activity_ticker_row.winfo_manager():
                    activity_ticker_row.pack_forget()
            except Exception:
                pass
        if notifications_body is not None:
            try:
                if not notifications_body.winfo_manager():
                    notifications_body.pack(fill=tk.X, padx=8, pady=(0, 8))
            except Exception:
                pass

    try:
        refresh_responsive_wraps()
    except Exception:
        pass


def _toggle_compact_activity_expansion():
    global compact_activity_expanded
    if not compact_ui_enabled:
        return
    compact_activity_expanded = not bool(compact_activity_expanded)
    _apply_compact_ui_layout(force=True)
    try:
        _mark_cps_ui_dirty(
            force_panel=False,
            sections=(UI_DIRTY_SECTION_NOTIFICATIONS | UI_DIRTY_SECTION_ECONOMY_LIVE),
        )
    except Exception:
        pass


def set_compact_ui_enabled(enabled, persist=False, announce=False):
    global compact_ui_enabled, compact_activity_expanded
    normalized = bool(enabled)
    changed = normalized != bool(compact_ui_enabled)
    compact_ui_enabled = normalized
    if not normalized:
        compact_activity_expanded = False
    _apply_compact_ui_layout(force=True)
    try:
        _mark_cps_ui_dirty(
            force_panel=False,
            sections=(UI_DIRTY_SECTION_NOTIFICATIONS | UI_DIRTY_SECTION_ECONOMY_LIVE),
        )
    except Exception:
        pass
    if changed and bool(persist):
        schedule_save(700)
    if changed and bool(announce):
        notify(
            "Compact UI enabled (F7)." if compact_ui_enabled else "Compact UI disabled (F7).",
            dedupe_key="compact_ui_toggle",
            ttl_sec=0.8,
        )
    return changed


def toggle_compact_ui(persist=False, announce=False):
    return set_compact_ui_enabled(not bool(compact_ui_enabled), persist=persist, announce=announce)


def _apply_shop_sidebar_layout(force=False):
    global shop_sidebar_layout_signature
    signature = bool(shop_sidebar_collapsed)
    if not force and signature == shop_sidebar_layout_signature:
        return
    shop_sidebar_layout_signature = signature

    if right_panel is not None:
        try:
            right_panel.config(
                width=(SHOP_SIDEBAR_COLLAPSED_WIDTH if shop_sidebar_collapsed else SHOP_SIDEBAR_EXPANDED_WIDTH)
            )
        except Exception:
            pass

    if shop_sidebar_toggle_button is not None and shop_sidebar_toggle_button.winfo_exists():
        try:
            shop_sidebar_toggle_button.config(
                text=("Shop »" if shop_sidebar_collapsed else "Shop «"),
                width=(6 if shop_sidebar_collapsed else 8),
            )
        except Exception:
            pass

    if upgrades_canvas is not None and upgrades_canvas.winfo_exists():
        try:
            if shop_sidebar_collapsed:
                if upgrades_canvas.winfo_manager():
                    upgrades_canvas.pack_forget()
            elif not upgrades_canvas.winfo_manager():
                upgrades_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        except Exception:
            pass

    if upgrades_scrollbar is not None and upgrades_scrollbar.winfo_exists():
        try:
            if shop_sidebar_collapsed:
                if upgrades_scrollbar.winfo_manager():
                    upgrades_scrollbar.pack_forget()
            elif not upgrades_scrollbar.winfo_manager():
                upgrades_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        except Exception:
            pass

    if not shop_sidebar_collapsed:
        try:
            refresh_upgrades_panel()
        except Exception:
            pass
    try:
        refresh_responsive_wraps()
    except Exception:
        pass


def set_shop_sidebar_collapsed(collapsed, persist=False, announce=False):
    global shop_sidebar_collapsed
    normalized = bool(collapsed)
    changed = normalized != bool(shop_sidebar_collapsed)
    shop_sidebar_collapsed = normalized
    _apply_shop_sidebar_layout(force=True)
    if changed and bool(persist):
        schedule_save(700)
    if changed and bool(announce):
        notify(
            "Shop sidebar collapsed (F8)." if shop_sidebar_collapsed else "Shop sidebar expanded (F8).",
            dedupe_key="shop_sidebar_toggle",
            ttl_sec=0.8,
        )
    return changed


def toggle_shop_sidebar(persist=False, announce=False):
    return set_shop_sidebar_collapsed(not bool(shop_sidebar_collapsed), persist=persist, announce=announce)


def refresh_responsive_wraps(event=None):
    """Keep key text blocks wrapping inside their cards so side panels don't collapse."""
    try:
        stats_inner_width = max(180, int(stats_card.winfo_width()) - 24)
    except Exception:
        stats_inner_width = 360
    for label_widget in (
        stats_click_value_label,
        stats_cps_label,
        stats_playtime_label,
        stats_buildings_label,
        stats_dimension_label,
        stats_shards_label,
        stats_live_players_label,
        stats_upgrade_hint_label,
    ):
        try:
            label_widget.config(
                wraplength=stats_inner_width,
                justify=tk.LEFT,
                anchor="w",
            )
        except Exception:
            pass

    try:
        click_power_status_label.config(justify=tk.LEFT, anchor="w")
    except Exception:
        pass

    try:
        economy_inner_width = max(130, int(right_panel.winfo_width()) - 62)
    except Exception:
        economy_inner_width = 240
    for info_label in list(building_info_labels.values()) + list(economy_upgrade_info_labels.values()):
        try:
            info_label.config(wraplength=economy_inner_width, justify=tk.LEFT, anchor="w")
        except Exception:
            pass

    try:
        activity_inner_width = max(180, int(notifications_frame.winfo_width()) - 20)
    except Exception:
        activity_inner_width = 320
    if active_event_counter_label is not None:
        try:
            active_event_counter_label.config(
                wraplength=activity_inner_width,
                justify=tk.LEFT,
                anchor="w",
            )
        except Exception:
            pass
    if activity_ticker_label is not None:
        try:
            activity_ticker_label.config(justify=tk.LEFT, anchor="w")
        except Exception:
            pass

    try:
        _apply_quick_actions_responsive_layout(host_width=int(left_panel.winfo_width()))
    except Exception:
        pass


stats_card.bind("<Configure>", refresh_responsive_wraps, add="+")
click_power_card.bind("<Configure>", refresh_responsive_wraps, add="+")

MAX_NOTIFICATIONS = 240
NOTIFICATION_DEDUPE_TTL_SEC = 6.0
NOTIFICATION_DEDUPE_MAX_KEYS = 512
MAX_ACHIEVEMENT_TOAST_QUEUE = 64
MAX_LEVEL_UP_OVERLAY_QUEUE = 5
notifications = deque(maxlen=MAX_NOTIFICATIONS)
notifications_rendered_count = 0
notification_dedupe_timestamps = {}
achievement_toast_queue = deque(maxlen=MAX_ACHIEVEMENT_TOAST_QUEUE)
achievement_toast_window = None
achievement_toast_job = None
level_up_overlay_queue = deque(maxlen=MAX_LEVEL_UP_OVERLAY_QUEUE)
level_up_overlay_window = None
level_up_overlay_job = None


def _track_runtime_queue_watermarks():
    global max_notifications_queue_seen, max_achievement_toast_queue_seen, max_level_up_overlay_queue_seen
    global max_effect_particles_seen, max_floating_text_effects_seen
    max_notifications_queue_seen = max(max_notifications_queue_seen, len(notifications))
    max_achievement_toast_queue_seen = max(max_achievement_toast_queue_seen, len(achievement_toast_queue))
    max_level_up_overlay_queue_seen = max(max_level_up_overlay_queue_seen, len(level_up_overlay_queue))
    max_effect_particles_seen = max(max_effect_particles_seen, len(effects_particles))
    max_floating_text_effects_seen = max(max_floating_text_effects_seen, len(floating_text_effects))


_track_runtime_queue_watermarks()
notifications_frame = tk.Frame(
    top_cards_row,
    bg=UI_CARD,
    relief=tk.FLAT,
    borderwidth=0,
    highlightthickness=1,
    highlightbackground=UI_BORDER,
)
notifications_frame.grid(row=0, column=1, sticky="nsew", padx=(4, 8), pady=(8, 0))

notifications_title = tk.Label(
    notifications_frame,
    text="Activity",
    font=("Segoe UI", 10, "bold"),
    fg=UI_TEXT_PRIMARY,
    bg=UI_CARD
)
notifications_title.pack(anchor="w", padx=8, pady=(6, 2))

active_event_counter_row = tk.Frame(notifications_frame, bg=UI_CARD, borderwidth=0, highlightthickness=0)
active_event_counter_row.pack(anchor="w", fill=tk.X, padx=8, pady=(0, 4))
active_event_counter_icon_label = tk.Label(active_event_counter_row, bg=UI_CARD, borderwidth=0, highlightthickness=0)
active_event_counter_icon_label.pack(side=tk.LEFT, padx=(0, 6))
active_event_counter_label = tk.Label(
    active_event_counter_row,
    textvariable=active_event_counter_var,
    font=("Segoe UI", 9, "bold"),
    fg=UI_TEXT_MUTED,
    bg=UI_CARD,
    justify=tk.LEFT,
    anchor="w",
)
active_event_counter_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

activity_ticker_row = tk.Frame(notifications_frame, bg=UI_CARD, borderwidth=0, highlightthickness=0)
activity_ticker_label = tk.Label(
    activity_ticker_row,
    textvariable=activity_ticker_var,
    font=("Segoe UI", 9, "bold"),
    fg=UI_TEXT_MUTED,
    bg=UI_CARD,
    anchor="w",
    justify=tk.LEFT,
)
activity_ticker_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
activity_ticker_toggle_button = tk.Button(
    activity_ticker_row,
    text="Expand",
    width=8,
    command=_toggle_compact_activity_expansion,
    relief=tk.FLAT,
    borderwidth=1,
    bg="#e2e8f0",
    activebackground="#cbd5e1",
    fg=UI_TEXT_PRIMARY,
)
activity_ticker_toggle_button.pack(side=tk.RIGHT, padx=(6, 0))

notifications_body = tk.Frame(notifications_frame, bg=UI_CARD, borderwidth=0, highlightthickness=0)
notifications_body.pack(fill=tk.X, padx=8, pady=(0, 8))

notifications_scrollbar = ttk.Scrollbar(notifications_body, orient="vertical")

notifications_text = Text(
    notifications_body,
    height=6,
    width=28,
    state="disabled",
    wrap="word",
    font=("Segoe UI", 9, "bold"),
    bg="#f1f5f9",
    fg="#0f172a",
    insertbackground="#0f172a",
    relief=tk.FLAT,
    borderwidth=0,
    yscrollcommand=notifications_scrollbar.set,
)
notifications_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
notifications_scrollbar.config(command=notifications_text.yview)
notifications_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)


def _safe_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(str(value).strip()))
        except Exception:
            return int(default)


def _mousewheel_steps_from_event(event):
    delta = _safe_int(getattr(event, "delta", 0), 0)
    if delta != 0:
        steps = int(-1 * (delta / 120))
        if steps == 0:
            return -1 if delta > 0 else 1
        return steps

    event_num = _safe_int(getattr(event, "num", 0), 0)
    if event_num == 4:
        return -1
    if event_num == 5:
        return 1
    return 0


def _on_activity_mousewheel(event):
    steps = _mousewheel_steps_from_event(event)
    if steps != 0:
        try:
            notifications_text.yview_scroll(steps, "units")
        except Exception:
            pass
    return "break"


notifications_text.bind("<Enter>", lambda _event: notifications_text.bind_all("<MouseWheel>", _on_activity_mousewheel))
notifications_text.bind("<Leave>", lambda _event: notifications_text.unbind_all("<MouseWheel>"))
notifications_text.bind("<Enter>", lambda _event: notifications_text.bind_all("<Button-4>", _on_activity_mousewheel), add="+")
notifications_text.bind("<Enter>", lambda _event: notifications_text.bind_all("<Button-5>", _on_activity_mousewheel), add="+")
notifications_text.bind("<Leave>", lambda _event: notifications_text.unbind_all("<Button-4>"), add="+")
notifications_text.bind("<Leave>", lambda _event: notifications_text.unbind_all("<Button-5>"), add="+")


def _normalize_notification_dedupe_key(message, dedupe_key=None):
    key_value = dedupe_key if dedupe_key is not None else message
    return str(key_value or "").strip().lower()


def _prune_notification_dedupe_state(now_ts):
    if len(notification_dedupe_timestamps) <= NOTIFICATION_DEDUPE_MAX_KEYS:
        return
    stale_keys = []
    for dedupe_key, seen_ts in list(notification_dedupe_timestamps.items()):
        if (float(now_ts) - float(seen_ts)) > (NOTIFICATION_DEDUPE_TTL_SEC * 2.5):
            stale_keys.append(dedupe_key)
    for dedupe_key in stale_keys:
        notification_dedupe_timestamps.pop(dedupe_key, None)
    if len(notification_dedupe_timestamps) <= NOTIFICATION_DEDUPE_MAX_KEYS:
        return
    oldest_by_ts = sorted(notification_dedupe_timestamps.items(), key=lambda item: float(item[1]))
    remove_count = len(notification_dedupe_timestamps) - NOTIFICATION_DEDUPE_MAX_KEYS
    for dedupe_key, _ in oldest_by_ts[:remove_count]:
        notification_dedupe_timestamps.pop(dedupe_key, None)


def _notification_should_emit(message, now_ts=None, dedupe_key=None, ttl_sec=NOTIFICATION_DEDUPE_TTL_SEC, critical=False):
    if critical:
        return True
    safe_ttl = max(0.0, float(ttl_sec or 0.0))
    if safe_ttl <= 0:
        return True
    current_ts = float(now_ts if now_ts is not None else time.time())
    key = _normalize_notification_dedupe_key(message, dedupe_key=dedupe_key)
    if not key:
        return True
    last_seen_ts = float(notification_dedupe_timestamps.get(key, 0.0))
    if last_seen_ts > 0 and (current_ts - last_seen_ts) < safe_ttl:
        return False
    notification_dedupe_timestamps[key] = current_ts
    _prune_notification_dedupe_state(current_ts)
    return True


def _render_notifications_text(force_rebuild=False, appended_line=None, expected_before_count=None):
    global notifications_rendered_count
    if notifications_text is None or not notifications_text.winfo_exists():
        notifications_rendered_count = len(notifications)
        _update_activity_ticker_from_notifications(latest_line=appended_line)
        return
    notifications_text.config(state="normal")
    before_count = int(expected_before_count) if expected_before_count is not None else int(notifications_rendered_count)
    should_rebuild = bool(force_rebuild) or int(notifications_rendered_count) != before_count
    if should_rebuild:
        notifications_text.delete("1.0", tk.END)
        if notifications:
            notifications_text.insert(tk.END, "\n".join(notifications))
    elif appended_line is not None:
        if before_count > 0:
            notifications_text.insert(tk.END, "\n")
        notifications_text.insert(tk.END, str(appended_line))
    notifications_text.see(tk.END)
    notifications_text.config(state="disabled")
    notifications_rendered_count = len(notifications)
    _update_activity_ticker_from_notifications(latest_line=appended_line)


def notify(message, *, dedupe_key=None, ttl_sec=NOTIFICATION_DEDUPE_TTL_SEC, critical=False):
    global notifications_rendered_count
    now_ts = time.time()
    if not _notification_should_emit(message, now_ts=now_ts, dedupe_key=dedupe_key, ttl_sec=ttl_sec, critical=critical):
        return False
    timestamp = time.strftime("%H:%M:%S")
    line = f"[{timestamp}] {str(message)}"
    before_len = len(notifications)
    notifications.append(line)
    _track_runtime_queue_watermarks()
    dropped_oldest = len(notifications) <= before_len
    _update_activity_ticker_from_notifications(latest_line=line)
    if compact_ui_enabled and not compact_activity_expanded:
        notifications_rendered_count = len(notifications)
    else:
        _render_notifications_text(
            force_rebuild=bool(dropped_oldest),
            appended_line=line,
            expected_before_count=before_len,
        )
    try:
        _mark_cps_ui_dirty(force_panel=False, sections=UI_DIRTY_SECTION_NOTIFICATIONS)
    except Exception:
        pass
    return True


def _set_save_status(state_key, detail=""):
    global save_status_state, save_status_last_success_ts, save_status_last_error
    save_status_state = str(state_key or "idle")
    if save_status_state == "saved":
        save_status_last_success_ts = time.time()
        save_status_last_error = ""
    elif save_status_state == "error":
        save_status_last_error = str(detail or "Unknown error")
    if save_status_state == "queued":
        save_status_var.set("Save: queued...")
    elif save_status_state == "saving":
        save_status_var.set("Save: saving...")
    elif save_status_state == "saved":
        save_status_var.set("Save: saved just now")
    elif save_status_state == "error":
        save_status_var.set("Save: failed")
    else:
        save_status_var.set("Save: idle")
    if save_status_label is not None and save_status_label.winfo_exists():
        try:
            if save_status_state in ("queued", "saving"):
                save_status_label.config(fg="#1d4ed8")
            elif save_status_state == "saved":
                save_status_label.config(fg="#166534")
            elif save_status_state == "error":
                save_status_label.config(fg="#b91c1c")
            else:
                save_status_label.config(fg=UI_TEXT_MUTED)
        except Exception:
            pass


def refresh_save_status_label():
    if save_status_state in ("queued", "saving"):
        return
    if save_status_state == "error":
        save_status_var.set("Save: failed")
        return
    if save_status_last_success_ts <= 0:
        save_status_var.set("Save: idle")
        return
    elapsed = int(max(0, time.time() - float(save_status_last_success_ts)))
    if elapsed < 2:
        text = "Save: saved just now"
    elif elapsed < 60:
        text = f"Save: saved {elapsed}s ago"
    else:
        text = f"Save: saved {elapsed // 60}m ago"
    save_status_var.set(text)


def apply_standard_modal_shell(window):
    """Apply a consistent shell style for game popups/modals."""
    if window is None:
        return
    try:
        window.configure(bg=UI_SURFACE, highlightthickness=1, highlightbackground=UI_BORDER)
    except Exception:
        pass


def _widget_accepts_text_input(widget):
    if widget is None:
        return False
    try:
        widget_class = str(widget.winfo_class() or "").strip().lower()
    except Exception:
        widget_class = ""
    return widget_class in {
        "entry",
        "text",
        "spinbox",
        "ttk::entry",
        "ttk::combobox",
        "combobox",
    }


def _bind_modal_shortcuts(window, close_action=None, default_button=None, focus_widget=None):
    """Apply lightweight keyboard/focus defaults for toplevel windows."""
    if window is None:
        return

    def _safe_close():
        try:
            if callable(close_action):
                close_action()
            else:
                window.destroy()
        except Exception:
            pass

    def _on_escape(_event=None):
        _safe_close()
        return "break"

    window.bind("<Escape>", _on_escape, add="+")
    window.bind("<Control-w>", _on_escape, add="+")

    if default_button is not None:
        def _on_enter(_event=None):
            focused = None
            try:
                focused = window.focus_get()
            except Exception:
                focused = None
            if _widget_accepts_text_input(focused):
                return None
            try:
                default_button.invoke()
            except Exception:
                return None
            return "break"

        window.bind("<Return>", _on_enter, add="+")
        window.bind("<KP_Enter>", _on_enter, add="+")

    target_widget = focus_widget if focus_widget is not None else default_button
    if target_widget is not None:
        def _focus_target():
            try:
                if target_widget.winfo_exists():
                    target_widget.focus_set()
            except Exception:
                pass
        try:
            window.after(40, _focus_target)
        except Exception:
            pass


def _center_toplevel_to_parent(window, width, height, parent=None):
    host = parent if parent is not None else root
    try:
        if host is not None and host.winfo_exists():
            host.update_idletasks()
            base_x = int(host.winfo_rootx())
            base_y = int(host.winfo_rooty())
            host_w = max(width + 40, int(host.winfo_width()))
            host_h = max(height + 40, int(host.winfo_height()))
            pos_x = base_x + max(0, (host_w - width) // 2)
            pos_y = base_y + max(0, (host_h - height) // 3)
        else:
            raise RuntimeError("host unavailable")
    except Exception:
        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        pos_x = max(0, (screen_w - width) // 2)
        pos_y = max(0, (screen_h - height) // 3)
    try:
        window.geometry(f"{width}x{height}+{int(pos_x)}+{int(pos_y)}")
    except Exception:
        pass


def _format_duration_compact(seconds):
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes}m {secs}s"
    if minutes > 0:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def _set_playtime_base_seconds(seconds, now_perf=None):
    global playtime_total_base_seconds, playtime_session_start_perf
    try:
        playtime_total_base_seconds = max(0.0, float(seconds))
    except Exception:
        playtime_total_base_seconds = 0.0
    playtime_session_start_perf = float(time.perf_counter() if now_perf is None else now_perf)


def _get_total_playtime_seconds(now_perf=None):
    now_value = float(time.perf_counter() if now_perf is None else now_perf)
    elapsed = max(0.0, now_value - float(playtime_session_start_perf))
    return max(0.0, float(playtime_total_base_seconds) + elapsed)


def refresh_playtime_counter_label():
    stats_playtime_var.set(f"Playtime: {_format_duration_compact(_get_total_playtime_seconds())}")


def _set_dimensions_state(raw_state):
    global dimensions_state, dimension_modifiers_cache
    dimensions_state = normalize_dimension_state(raw_state)
    dimension_modifiers_cache = get_active_dimension_modifiers(dimensions_state)
    return dimensions_state


def _serialize_backpack_for_save(raw_backpack=None):
    source = raw_backpack if isinstance(raw_backpack, dict) else {}

    def _normalize_values(key):
        values = source.get(key, [])
        if not isinstance(values, (list, tuple, set)):
            values = []
        return sorted({str(value).strip() for value in values if str(value).strip()})

    return {
        "songs": _normalize_values("songs"),
        "skins": _normalize_values("skins"),
        "backgrounds": _normalize_values("backgrounds"),
    }


def _merge_backpack_ownership(*raw_backpacks):
    merged = {"songs": set(), "skins": set(), "backgrounds": set()}
    for raw in raw_backpacks:
        normalized = _normalize_loaded_backpack(raw)
        for key in ("songs", "skins", "backgrounds"):
            values = normalized.get(key, set())
            if isinstance(values, set):
                merged[key].update(values)
    return merged


def _sync_shared_cosmetics_in_profiles(profiles_map, runtime_backpack=None):
    if not isinstance(profiles_map, dict):
        normalized_runtime = _normalize_loaded_backpack(runtime_backpack if runtime_backpack is not None else backpack)
        return _serialize_backpack_for_save(normalized_runtime)

    profile_backpacks = []
    for profile_payload in profiles_map.values():
        if not isinstance(profile_payload, dict):
            continue
        profile_backpacks.append(profile_payload.get("backpack", {}))

    merged_sets = _merge_backpack_ownership(
        runtime_backpack if runtime_backpack is not None else backpack,
        *profile_backpacks,
    )
    merged_serialized = _serialize_backpack_for_save(merged_sets)
    for profile_payload in profiles_map.values():
        if not isinstance(profile_payload, dict):
            continue
        profile_payload["backpack"] = dict(merged_serialized)
    return merged_serialized


def _sync_shared_cosmetics_across_dimension_profiles():
    global backpack, dimension_profiles
    merged_serialized = _sync_shared_cosmetics_in_profiles(dimension_profiles, runtime_backpack=backpack)
    backpack = _normalize_loaded_backpack(merged_serialized)
    return merged_serialized


def _default_dimension_profile_payload(dimension_id=DEFAULT_DIMENSION_ID):
    defaults = economy_engine.default_player_state().to_dict()
    starter_songs = _available_free_song_keys_for_dimension(dimension_id)
    starter_song = starter_songs[0] if starter_songs else ""
    return {
        "economy_state": defaults,
        "level": 1,
        "current_xp": 0,
        "xp_for_next_level": int(calculate_xp_for_level(1)),
        "backpack": {
            "songs": list(starter_songs),
            "skins": ["cookie"],
            "backgrounds": ["white"],
        },
        "secret_song_revealed": False,
        "current_song": str(starter_song),
        "starter_playlist_active": bool(len(starter_songs) >= 2),
        "current_skin": "cookie",
        "current_background": "white",
        "time_lab_purchase_count": 0,
        "time_lab_ownership_confirmed": False,
    }


def _normalize_dimension_profile_payload(raw_profile, fallback_profile=None, dimension_id=DEFAULT_DIMENSION_ID):
    base_profile = (
        fallback_profile
        if isinstance(fallback_profile, dict)
        else _default_dimension_profile_payload(dimension_id=dimension_id)
    )
    source = raw_profile if isinstance(raw_profile, dict) else {}
    source_economy = source.get("economy_state", base_profile.get("economy_state", {}))
    if not isinstance(source_economy, dict):
        source_economy = {}
    try:
        profile_state = PlayerEconomyState.from_dict(source_economy, economy_engine.building_ids)
    except Exception:
        profile_state = economy_engine.default_player_state()
    economy_engine.normalize_state(profile_state)

    raw_backpack = source.get("backpack", base_profile.get("backpack", {}))
    backpack_sets = _normalize_loaded_backpack(raw_backpack)
    songs_owned = backpack_sets.get("songs")
    if not isinstance(songs_owned, set):
        songs_owned = set()
        backpack_sets["songs"] = songs_owned
    for locked_song in _dimension_locked_song_keys(dimension_id):
        # Keep ownership global across dimensions; visibility/playback is gated elsewhere.
        if locked_song in songs_owned:
            pass
    for free_song_key in _available_free_song_keys_for_dimension(dimension_id):
        songs_owned.add(free_song_key)
    serialized_backpack = _serialize_backpack_for_save(backpack_sets)

    raw_skin = str(source.get("current_skin", base_profile.get("current_skin", "cookie")) or "cookie").strip()
    current_skin_value = raw_skin if raw_skin in SKINS else "cookie"
    if current_skin_value not in backpack_sets.get("skins", set()):
        current_skin_value = "cookie"

    raw_background = str(
        source.get("current_background", base_profile.get("current_background", "white")) or "white"
    ).strip()
    current_background_value = raw_background if raw_background in BACKGROUNDS else "white"
    if current_background_value not in backpack_sets.get("backgrounds", set()):
        current_background_value = "white"

    raw_song = str(source.get("current_song", base_profile.get("current_song", "")) or "").strip()
    songs_owned = backpack_sets.get("songs", set())
    locked_song_keys = _dimension_locked_song_keys(dimension_id)
    if raw_song and raw_song not in SONGS:
        raw_song = ""
    if raw_song and raw_song in locked_song_keys:
        raw_song = ""
    if raw_song and raw_song not in songs_owned:
        raw_song = ""
    if not raw_song:
        starter_songs = [
            song_key
            for song_key in _available_free_song_keys_for_dimension(dimension_id)
            if song_key in songs_owned
        ]
        raw_song = starter_songs[0] if starter_songs else ""

    try:
        level_value = max(1, int(source.get("level", base_profile.get("level", 1))))
    except Exception:
        level_value = 1
    try:
        xp_for_next = max(
            1,
            int(source.get("xp_for_next_level", base_profile.get("xp_for_next_level", calculate_xp_for_level(level_value)))),
        )
    except Exception:
        xp_for_next = max(1, int(calculate_xp_for_level(level_value)))
    try:
        current_xp_value = max(0, int(source.get("current_xp", base_profile.get("current_xp", 0))))
    except Exception:
        current_xp_value = 0
    if current_xp_value >= xp_for_next:
        current_xp_value = max(0, xp_for_next - 1)

    try:
        purchase_count = max(
            0,
            int(source.get("time_lab_purchase_count", base_profile.get("time_lab_purchase_count", 0))),
        )
    except Exception:
        purchase_count = 0
    confirmed_default = purchase_count > 0
    ownership_confirmed = bool(
        source.get(
            "time_lab_ownership_confirmed",
            base_profile.get("time_lab_ownership_confirmed", confirmed_default),
        )
    )
    starter_playlist = bool(
        source.get(
            "starter_playlist_active",
            base_profile.get("starter_playlist_active", False),
        )
    )
    return {
        "economy_state": profile_state.to_dict(),
        "level": int(level_value),
        "current_xp": int(current_xp_value),
        "xp_for_next_level": int(xp_for_next),
        "backpack": serialized_backpack,
        "secret_song_revealed": bool(source.get("secret_song_revealed", base_profile.get("secret_song_revealed", False))),
        "current_song": str(raw_song),
        "starter_playlist_active": bool(starter_playlist),
        "current_skin": str(current_skin_value),
        "current_background": str(current_background_value),
        "time_lab_purchase_count": int(purchase_count),
        "time_lab_ownership_confirmed": bool(ownership_confirmed),
    }


def _capture_active_dimension_profile_payload():
    active_dimension_id = _active_dimension_id()
    return _normalize_dimension_profile_payload(
        {
            "economy_state": economy_state.to_dict(),
            "level": int(level),
            "current_xp": int(current_xp),
            "xp_for_next_level": int(xp_for_next_level),
            "backpack": _serialize_backpack_for_save(backpack),
            "secret_song_revealed": bool(_secret_song_is_revealed()),
            "current_song": str(current_song or ""),
            "starter_playlist_active": bool(starter_playlist_active),
            "current_skin": str(current_skin or "cookie"),
            "current_background": str(current_background or "white"),
            "time_lab_purchase_count": int(max(0, time_lab_purchase_count)),
            "time_lab_ownership_confirmed": bool(time_lab_ownership_confirmed),
        },
        dimension_id=active_dimension_id,
    )


def _build_dimension_profiles_from_payload(save_payload):
    state_block = _enforce_dimension_state_invariants()
    active_dimension_id = str(state_block.get("active_dimension_id", DEFAULT_DIMENSION_ID))
    fallback_active_profile = _capture_active_dimension_profile_payload()

    raw_dimensions = save_payload.get("dimensions", {}) if isinstance(save_payload, dict) else {}
    if not isinstance(raw_dimensions, dict):
        raw_dimensions = {}
    raw_profiles = raw_dimensions.get("profiles", {})
    if not isinstance(raw_profiles, dict):
        raw_profiles = {}

    profiles = {}
    unlocked_ids = list(state_block.get("unlocked_dimension_ids", [DEFAULT_DIMENSION_ID]))
    if DEFAULT_DIMENSION_ID not in unlocked_ids:
        unlocked_ids.insert(0, DEFAULT_DIMENSION_ID)
    for dim_id in unlocked_ids:
        fallback = fallback_active_profile if dim_id == active_dimension_id else None
        profiles[str(dim_id)] = _normalize_dimension_profile_payload(
            raw_profiles.get(dim_id),
            fallback_profile=fallback,
            dimension_id=dim_id,
        )

    if active_dimension_id not in profiles:
        profiles[active_dimension_id] = _normalize_dimension_profile_payload(
            raw_profiles.get(active_dimension_id),
            fallback_profile=fallback_active_profile,
            dimension_id=active_dimension_id,
        )
    _sync_shared_cosmetics_in_profiles(profiles)
    return profiles


def _apply_dimension_profile_payload(profile_payload, *, apply_visuals=True, dimension_id=None):
    global economy_state, level, current_xp, xp_for_next_level
    global backpack, current_song, current_skin, current_background, secret_song_revealed
    global starter_playlist_active, time_lab_purchase_count, time_lab_ownership_confirmed
    global cookie_photo, passive_cps_buffer

    normalized_dimension_id = str(
        dimension_id
        if dimension_id is not None
        else _active_dimension_id()
    ).strip().lower()
    normalized = _normalize_dimension_profile_payload(
        profile_payload,
        dimension_id=normalized_dimension_id,
    )
    economy_state = PlayerEconomyState.from_dict(
        normalized.get("economy_state", {}),
        economy_engine.building_ids,
    )
    economy_engine.normalize_state(economy_state)

    level = int(max(1, normalized.get("level", 1)))
    xp_for_next_level = int(max(1, normalized.get("xp_for_next_level", calculate_xp_for_level(level))))
    current_xp = int(max(0, normalized.get("current_xp", 0)))
    if current_xp >= xp_for_next_level:
        current_xp = max(0, xp_for_next_level - 1)

    backpack = _normalize_loaded_backpack(normalized.get("backpack", {}))
    _ensure_default_free_songs_owned(dimension_id=normalized_dimension_id)
    secret_song_revealed = bool(normalized.get("secret_song_revealed", False))
    if SECRET_SONG_KEY in backpack.get("songs", set()):
        secret_song_revealed = True

    current_skin = str(normalized.get("current_skin", "cookie") or "cookie").strip() or "cookie"
    if current_skin not in backpack.get("skins", set()) or current_skin not in SKINS:
        current_skin = "cookie"
    current_background = str(normalized.get("current_background", "white") or "white").strip() or "white"
    if current_background not in backpack.get("backgrounds", set()) or current_background not in BACKGROUNDS:
        current_background = "white"
    current_song = str(normalized.get("current_song", "") or "").strip()
    if current_song and (current_song not in backpack.get("songs", set()) or current_song not in SONGS):
        current_song = ""

    starter_playlist_active = bool(normalized.get("starter_playlist_active", False))
    sequence = _starter_playlist_sequence()
    if starter_playlist_active and len(sequence) < 2:
        starter_playlist_active = False
    if not current_song and sequence:
        current_song = sequence[0]
        starter_playlist_active = len(sequence) >= 2

    time_lab_purchase_count = int(max(0, normalized.get("time_lab_purchase_count", 0)))
    time_lab_ownership_confirmed = bool(
        normalized.get("time_lab_ownership_confirmed", time_lab_purchase_count > 0)
    )

    passive_cps_buffer = 0.0
    click_rate_tracker.reset()
    passive_income_accumulator.set_fractional_buffer(0.0)
    passive_income_accumulator.reset()
    sync_legacy_economy_fields()

    if not bool(apply_visuals):
        return normalized

    try:
        if current_skin == "cookie" and cookie_photo is not None:
            pass
        else:
            image = load_skin_image(current_skin)
            if image is not None:
                cookie_photo = image
    except Exception:
        pass

    button_widget = globals().get("button")
    if button_widget is not None and button_widget.winfo_exists() and cookie_photo is not None:
        try:
            button_widget.config(image=cookie_photo, text="")
            button_widget.image = cookie_photo
        except Exception:
            pass

    try:
        apply_background(current_background, silent=True, persist=False)
    except Exception:
        pass

    _start_music_from_current_state(force=True)
    return normalized


def _active_dimension_modifier(key, default=1.0):
    try:
        value = float(dimension_modifiers_cache.get(str(key), default))
    except Exception:
        value = float(default)
    return max(0.0, value)


def _sanitize_nonnegative_timestamp(value):
    try:
        ts = float(value)
    except Exception:
        return 0.0
    if not math.isfinite(ts) or ts < 0:
        return 0.0
    return ts


def _enforce_dimension_state_invariants():
    normalized = normalize_dimension_state(dimensions_state)
    if normalized != dimensions_state:
        _set_dimensions_state(normalized)
        normalized = normalize_dimension_state(dimensions_state)
    return normalized


def _sanitize_paradox_progress_state():
    global chrono_shards, chrono_shop_levels, rift_overdrive_until_ts
    try:
        chrono_shards = max(0, int(chrono_shards))
    except Exception:
        chrono_shards = 0
    if not isinstance(chrono_shop_levels, dict):
        chrono_shop_levels = {}
    else:
        cleaned_levels = {}
        for key, value in chrono_shop_levels.items():
            try:
                cleaned_levels[str(key)] = max(0, int(value))
            except Exception:
                cleaned_levels[str(key)] = 0
        chrono_shop_levels = cleaned_levels
    _normalize_chrono_shop_state()
    rift_overdrive_until_ts = _sanitize_nonnegative_timestamp(rift_overdrive_until_ts)


def _active_dimension_id():
    state = _enforce_dimension_state_invariants()
    return str(state.get("active_dimension_id", DEFAULT_DIMENSION_ID)).strip().lower()


def _is_chrono_rift_unlocked():
    state = _enforce_dimension_state_invariants()
    return CHRONO_RIFT_ID in set(state.get("unlocked_dimension_ids", []))


def _should_show_chrono_ui():
    state = _enforce_dimension_state_invariants()
    return (
        CHRONO_RIFT_ID in set(state.get("unlocked_dimension_ids", []))
        and str(state.get("active_dimension_id", DEFAULT_DIMENSION_ID)).strip().lower() == CHRONO_RIFT_ID
    )


def get_building_display_name(tier_id, fallback_name=None, dimension_id=None):
    tier_key = str(tier_id or "").strip().lower()
    fallback = str(fallback_name or tier_key or "building").strip() or "building"
    dim_id = str(dimension_id if dimension_id is not None else _active_dimension_id()).strip().lower()
    if dim_id == CHRONO_RIFT_ID:
        override_name = str(PARADOX_BUILDING_NAME_OVERRIDES.get(tier_key, "")).strip()
        if override_name:
            return override_name
    return fallback


def _active_dimension_name():
    definition = get_active_dimension_definition(dimensions_state)
    return str(definition.get("name", "Default Dimension"))


def _dimension_modifiers_summary(modifiers):
    if not isinstance(modifiers, dict):
        modifiers = {}

    def _pct_text(multiplier):
        delta = (float(multiplier) - 1.0) * 100.0
        if abs(delta) < 0.01:
            return "0%"
        sign = "+" if delta > 0 else ""
        return f"{sign}{delta:.0f}%"

    return (
        f"Passive CPS {_pct_text(modifiers.get('passive_cps_multiplier', 1.0))}, "
        f"XP {_pct_text(modifiers.get('xp_gain_multiplier', 1.0))}, "
        f"Click {_pct_text(modifiers.get('click_value_multiplier', 1.0))}, "
        f"Costs {_pct_text(modifiers.get('purchase_cost_multiplier', 1.0))}"
    )


def _set_active_dimension(dimension_id, *, notify_player=True):
    global dimension_profiles, dimension_entered_ids
    dim_id = str(dimension_id or "").strip().lower()
    current_state = _enforce_dimension_state_invariants()
    if dim_id not in current_state.get("unlocked_dimension_ids", []):
        return False
    if dim_id == current_state.get("active_dimension_id"):
        return False

    if not isinstance(dimension_profiles, dict):
        dimension_profiles = {}
    previous_dimension_id = str(current_state.get("active_dimension_id", DEFAULT_DIMENSION_ID))
    dimension_profiles[previous_dimension_id] = _capture_active_dimension_profile_payload()
    if dim_id not in dimension_profiles:
        dimension_profiles[dim_id] = _default_dimension_profile_payload(dimension_id=dim_id)
    _sync_shared_cosmetics_in_profiles(dimension_profiles)
    if not isinstance(dimension_entered_ids, set):
        dimension_entered_ids = {DEFAULT_DIMENSION_ID}
    first_time_entry = dim_id not in dimension_entered_ids

    current_state["active_dimension_id"] = dim_id
    _set_dimensions_state(current_state)
    _apply_dimension_profile_payload(
        dimension_profiles.get(dim_id, _default_dimension_profile_payload(dimension_id=dim_id)),
        dimension_id=dim_id,
    )
    if first_time_entry:
        dimension_entered_ids.add(dim_id)
        if dim_id == CHRONO_RIFT_ID:
            change_volume(5.0)
        play_sfx("portal")
    else:
        play_sfx("teleport")
    if _should_show_chrono_ui():
        schedule_rift_event()
    else:
        _cancel_rift_event_schedule()
    if notify_player:
        notify(f"Entered {_active_dimension_name()}.")
    update_display(force_panel_refresh=True)
    # Persist immediately so update/restart flows cannot miss a recent dimension switch.
    save_game()
    return True


def _build_dimensions_save_block():
    global dimension_profiles, dimension_entered_ids
    normalized = normalize_dimension_state(dimensions_state)
    active_dimension_id = str(normalized.get("active_dimension_id", DEFAULT_DIMENSION_ID))
    if not isinstance(dimension_profiles, dict):
        dimension_profiles = {}
    _sync_shared_cosmetics_across_dimension_profiles()
    if not isinstance(dimension_entered_ids, set):
        dimension_entered_ids = {DEFAULT_DIMENSION_ID}
    dimension_entered_ids.add(DEFAULT_DIMENSION_ID)
    if active_dimension_id:
        dimension_entered_ids.add(active_dimension_id)
    dimension_profiles[active_dimension_id] = _capture_active_dimension_profile_payload()
    serialized_profiles = {}
    for dim_id in normalized.get("unlocked_dimension_ids", [DEFAULT_DIMENSION_ID]):
        serialized_profiles[str(dim_id)] = _normalize_dimension_profile_payload(
            dimension_profiles.get(dim_id),
            fallback_profile=_default_dimension_profile_payload(dimension_id=dim_id),
            dimension_id=dim_id,
        )
    return {
        "active_dimension_id": active_dimension_id,
        "unlocked_dimension_ids": list(normalized.get("unlocked_dimension_ids", [DEFAULT_DIMENSION_ID])),
        "opened_gate_ids": list(normalized.get("opened_gate_ids", [])),
        "entered_dimension_ids": sorted(list(dimension_entered_ids)),
        "profiles": serialized_profiles,
    }


def _format_offline_multiplier_label(multiplier):
    """Format tiny offline multipliers so upgrades are visibly reflected in UI."""
    value = max(0.0, float(multiplier))
    if value < 0.1:
        factor_text = f"x{value:.4f}"
    elif value < 1.0:
        factor_text = f"x{value:.3f}"
    else:
        factor_text = f"x{value:.2f}"
    return f"{factor_text} ({value * 100.0:.2f}% of passive CPS)"


def show_offline_summary_modal(summary):
    if not isinstance(summary, dict):
        return
    earned = int(max(0, summary.get("earned", 0)))
    offline_seconds = int(max(0, summary.get("offline_seconds", 0)))
    if earned <= 0 or offline_seconds < OFFLINE_SUMMARY_MODAL_MIN_SECONDS:
        return

    cps_value = max(0.0, float(summary.get("cps", 0.0)))
    multiplier = max(0.0, float(summary.get("multiplier", get_offline_earnings_multiplier())))
    effective_offline_cps = cps_value * multiplier

    modal = tk.Toplevel(root)
    apply_standard_modal_shell(modal)
    modal.title("Offline Earnings")
    modal.transient(root)
    modal.resizable(False, False)

    card = tk.Frame(
        modal,
        bg=MODAL_CARD_BG,
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground=MODAL_BORDER,
    )
    card.pack(fill=tk.BOTH, expand=True, padx=UI_DIALOG_PAD_X, pady=UI_DIALOG_PAD_Y)

    tk.Frame(card, bg="#0ea5e9", height=4).pack(fill=tk.X)
    tk.Label(
        card,
        text="Welcome Back!",
        font=("Segoe UI", 13, "bold"),
        fg=MODAL_TEXT,
        bg=MODAL_CARD_BG,
    ).pack(anchor="w", padx=14, pady=(10, 2))
    tk.Label(
        card,
        text=f"You were away for {_format_duration_compact(offline_seconds)}",
        font=("Segoe UI", 9),
        fg=MODAL_TEXT_MUTED,
        bg=MODAL_CARD_BG,
    ).pack(anchor="w", padx=14, pady=(0, 10))

    rows = (
        ("Passive CPS at load", f"{format_cookies(int(round(cps_value)))}"),
        ("Offline multiplier", _format_offline_multiplier_label(multiplier)),
        ("Effective offline CPS", f"{format_cookies(int(round(effective_offline_cps)))}"),
        ("Total earned", f"+{format_cookies(earned)} cookies"),
    )
    for label_text, value_text in rows:
        row = tk.Frame(card, bg=MODAL_CARD_BG)
        row.pack(fill=tk.X, padx=14, pady=2)
        tk.Label(
            row,
            text=label_text,
            font=("Segoe UI", 9),
            fg=MODAL_TEXT_MUTED,
            bg=MODAL_CARD_BG,
            anchor="w",
        ).pack(side=tk.LEFT)
        tk.Label(
            row,
            text=value_text,
            font=("Segoe UI", 9, "bold"),
            fg=MODAL_TEXT,
            bg=MODAL_CARD_BG,
            anchor="e",
        ).pack(side=tk.RIGHT)

    tk.Button(
        card,
        text="Nice",
        command=modal.destroy,
        bg="#bae6fd",
        fg="#0f172a",
        activebackground="#7dd3fc",
        activeforeground="#0f172a",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#38bdf8",
        font=("Segoe UI", 10, "bold"),
        padx=16,
        pady=6,
        cursor="hand2",
    ).pack(anchor="e", padx=14, pady=(12, 12))

    _center_toplevel_to_parent(modal, 430, 265, parent=root)
    modal.grab_set()
    modal.focus_force()


def show_pending_offline_summary():
    global offline_summary_pending
    summary = offline_summary_pending
    offline_summary_pending = None
    if summary:
        try:
            show_offline_summary_modal(summary)
        except Exception:
            pass


def _open_themed_choice_dialog(
    title,
    message,
    choices,
    parent=None,
    icon="💬",
    accent="#38bdf8",
    default_key=None,
    cancel_key=None,
):
    """Shared styled dialog used instead of platform message boxes."""
    host = parent if parent is not None else root
    result = {"value": cancel_key}

    dialog = tk.Toplevel(host)
    apply_standard_modal_shell(dialog)
    dialog.title(str(title or APP_DISPLAY_NAME))
    dialog.transient(host)
    dialog.resizable(False, False)

    card = tk.Frame(
        dialog,
        bg=MODAL_CARD_BG,
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground=MODAL_BORDER,
    )
    card.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

    accent_bar = tk.Frame(card, bg=str(accent), height=4)
    accent_bar.pack(fill=tk.X, side=tk.TOP)

    header = tk.Frame(card, bg=MODAL_CARD_BG)
    header.pack(fill=tk.X, padx=14, pady=(10, 2))
    tk.Label(
        header,
        text=str(icon or "💬"),
        font=("Segoe UI Emoji", 16),
        bg=MODAL_CARD_BG,
        fg=MODAL_TEXT,
    ).pack(side=tk.LEFT)
    tk.Label(
        header,
        text=str(title or APP_DISPLAY_NAME),
        font=("Segoe UI", 11, "bold"),
        bg=MODAL_CARD_BG,
        fg=MODAL_TEXT,
        anchor="w",
    ).pack(side=tk.LEFT, padx=(8, 0))

    message_label = tk.Label(
        card,
        text=str(message or ""),
        font=("Segoe UI", 10),
        bg=MODAL_CARD_BG,
        fg=MODAL_TEXT_MUTED,
        justify=tk.LEFT,
        anchor="w",
        wraplength=470,
    )
    message_label.pack(fill=tk.X, padx=14, pady=(6, 12))

    button_row = tk.Frame(card, bg=MODAL_CARD_BG)
    button_row.pack(fill=tk.X, padx=14, pady=(0, 12))

    button_specs = list(choices or [])
    if not button_specs:
        button_specs = [("ok", "OK", "#dbeafe", "#bfdbfe")]
    if default_key is None:
        default_key = button_specs[0][0]
    if cancel_key is None:
        cancel_key = button_specs[-1][0]

    button_by_key = {}

    def choose(choice_key):
        result["value"] = choice_key
        try:
            dialog.grab_release()
        except Exception:
            pass
        try:
            dialog.destroy()
        except Exception:
            pass

    for choice_key, caption, normal_bg, hover_bg in button_specs:
        btn = tk.Button(
            button_row,
            text=str(caption),
            command=lambda ck=choice_key: choose(ck),
            width=14,
        )
        style_action_button(btn, normal_bg=str(normal_bg), hover_bg=str(hover_bg))
        btn.pack(side=tk.RIGHT, padx=(6, 0))
        button_by_key[choice_key] = btn

    def on_close():
        choose(cancel_key)

    def on_enter(_event=None):
        choose(default_key)
        return "break"

    def on_escape(_event=None):
        choose(cancel_key)
        return "break"

    dialog.protocol("WM_DELETE_WINDOW", on_close)
    dialog.bind("<Escape>", on_escape)
    dialog.bind("<Return>", on_enter)
    message_text = str(message or "")
    estimated_lines = max(2, message_text.count("\n") + int(math.ceil(len(message_text) / 58.0)))
    dialog_height = int(min(380, max(220, 132 + (estimated_lines * 15))))
    _center_toplevel_to_parent(dialog, width=540, height=dialog_height, parent=host)

    try:
        dialog.grab_set()
    except Exception:
        pass
    try:
        button_by_key.get(default_key, next(iter(button_by_key.values()))).focus_set()
    except Exception:
        pass
    try:
        dialog.wait_window()
    except Exception:
        pass
    return result["value"]


def ask_themed_yes_no(
    title,
    message,
    parent=None,
    yes_text="Yes",
    no_text="No",
    icon="❓",
    accent="#38bdf8",
):
    choice = _open_themed_choice_dialog(
        title=title,
        message=message,
        choices=[
            ("yes", yes_text, "#dcfce7", "#bbf7d0"),
            ("no", no_text, "#e2e8f0", "#cbd5e1"),
        ],
        parent=parent,
        icon=icon,
        accent=accent,
        default_key="yes",
        cancel_key="no",
    )
    return choice == "yes"


def ask_themed_yes_no_cancel(
    title,
    message,
    parent=None,
    yes_text="Yes",
    no_text="No",
    cancel_text="Cancel",
    icon="❓",
    accent="#38bdf8",
):
    choice = _open_themed_choice_dialog(
        title=title,
        message=message,
        choices=[
            ("yes", yes_text, "#dcfce7", "#bbf7d0"),
            ("no", no_text, "#ede9fe", "#ddd6fe"),
            ("cancel", cancel_text, "#e2e8f0", "#cbd5e1"),
        ],
        parent=parent,
        icon=icon,
        accent=accent,
        default_key="yes",
        cancel_key="cancel",
    )
    if choice == "yes":
        return True
    if choice == "no":
        return False
    return None


def show_themed_info(
    title,
    message,
    parent=None,
    ok_text="OK",
    icon="ℹ️",
    accent="#38bdf8",
):
    _open_themed_choice_dialog(
        title=title,
        message=message,
        choices=[
            ("ok", ok_text, "#dbeafe", "#bfdbfe"),
        ],
        parent=parent,
        icon=icon,
        accent=accent,
        default_key="ok",
        cancel_key="ok",
    )


def ask_gamble_roll(current_cookies):
    """Dedicated gamble modal with explicit risk/reward preview."""
    host = root
    current = max(0, int(current_cookies))
    result = {"accepted": False}
    refresh_job = {"id": None}

    dialog = tk.Toplevel(host)
    apply_standard_modal_shell(dialog)
    dialog.title("Gamble?")
    dialog.transient(host)
    dialog.resizable(False, False)

    card = tk.Frame(
        dialog,
        bg=MODAL_CARD_BG,
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground=MODAL_BORDER,
    )
    card.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

    tk.Frame(card, bg="#7c3aed", height=4).pack(fill=tk.X, side=tk.TOP)

    header = tk.Frame(card, bg=MODAL_CARD_BG)
    header.pack(fill=tk.X, padx=14, pady=(10, 4))
    tk.Label(
        header,
        text="🎲",
        font=("Segoe UI Emoji", 18),
        bg=MODAL_CARD_BG,
        fg=MODAL_TEXT,
    ).pack(side=tk.LEFT)
    tk.Label(
        header,
        text="High-Risk Gamble",
        font=("Segoe UI", 12, "bold"),
        bg=MODAL_CARD_BG,
        fg=MODAL_TEXT,
        anchor="w",
    ).pack(side=tk.LEFT, padx=(8, 0))

    current_var = tk.StringVar(value="")
    win_gain_var = tk.StringVar(value="")
    win_after_var = tk.StringVar(value="")
    lose_amount_var = tk.StringVar(value="")
    lose_after_var = tk.StringVar(value="")
    roll_text_var = tk.StringVar(value="")
    hint_var = tk.StringVar(value="Tip: only roll if you can handle the loss.")

    tk.Label(
        card,
        textvariable=current_var,
        font=("Segoe UI", 10, "bold"),
        bg=MODAL_CARD_BG,
        fg="#c4b5fd",
        anchor="w",
    ).pack(fill=tk.X, padx=14, pady=(0, 10))

    outcomes = tk.Frame(card, bg=MODAL_CARD_BG)
    outcomes.pack(fill=tk.X, padx=14, pady=(0, 10))
    outcomes.grid_columnconfigure(0, weight=1)
    outcomes.grid_columnconfigure(1, weight=1)

    win_card = tk.Frame(
        outcomes,
        bg="#052e16",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#166534",
    )
    win_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
    tk.Label(
        win_card,
        text="WIN (50%)",
        font=("Segoe UI", 9, "bold"),
        bg="#052e16",
        fg="#86efac",
        anchor="w",
    ).pack(fill=tk.X, padx=8, pady=(7, 1))
    tk.Label(
        win_card,
        textvariable=win_gain_var,
        font=("Segoe UI", 10, "bold"),
        bg="#052e16",
        fg="#dcfce7",
        anchor="w",
    ).pack(fill=tk.X, padx=8, pady=(0, 1))
    tk.Label(
        win_card,
        textvariable=win_after_var,
        font=("Segoe UI", 8),
        bg="#052e16",
        fg="#bbf7d0",
        anchor="w",
    ).pack(fill=tk.X, padx=8, pady=(0, 7))

    lose_card = tk.Frame(
        outcomes,
        bg="#450a0a",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#b91c1c",
    )
    lose_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
    tk.Label(
        lose_card,
        text="LOSE (50%)",
        font=("Segoe UI", 9, "bold"),
        bg="#450a0a",
        fg="#fca5a5",
        anchor="w",
    ).pack(fill=tk.X, padx=8, pady=(7, 1))
    tk.Label(
        lose_card,
        textvariable=lose_amount_var,
        font=("Segoe UI", 10, "bold"),
        bg="#450a0a",
        fg="#fee2e2",
        anchor="w",
    ).pack(fill=tk.X, padx=8, pady=(0, 1))
    tk.Label(
        lose_card,
        textvariable=lose_after_var,
        font=("Segoe UI", 8),
        bg="#450a0a",
        fg="#fecaca",
        anchor="w",
    ).pack(fill=tk.X, padx=8, pady=(0, 7))

    hint = tk.Label(
        card,
        textvariable=hint_var,
        font=("Segoe UI", 9),
        bg=MODAL_CARD_BG,
        fg=MODAL_TEXT_MUTED,
        anchor="w",
    )
    hint.pack(fill=tk.X, padx=14, pady=(0, 10))

    button_row = tk.Frame(card, bg=MODAL_CARD_BG)
    button_row.pack(fill=tk.X, padx=14, pady=(0, 12))

    roll_btn = tk.Button(
        button_row,
        textvariable=roll_text_var,
        command=lambda: choose(True),
        width=34,
    )
    style_action_button(roll_btn, normal_bg="#ddd6fe", hover_bg="#c4b5fd")
    roll_btn.pack(side=tk.RIGHT)

    skip_btn = tk.Button(
        button_row,
        text="Skip",
        command=lambda: choose(False),
        width=12,
    )
    style_action_button(skip_btn, normal_bg="#e2e8f0", hover_bg="#cbd5e1")
    skip_btn.pack(side=tk.RIGHT, padx=(0, 8))

    def choose(accepted):
        if refresh_job["id"] is not None:
            try:
                dialog.after_cancel(refresh_job["id"])
            except Exception:
                pass
            refresh_job["id"] = None
        result["accepted"] = bool(accepted)
        try:
            dialog.grab_release()
        except Exception:
            pass
        try:
            dialog.destroy()
        except Exception:
            pass

    dialog.protocol("WM_DELETE_WINDOW", lambda: choose(False))

    def on_escape(_event=None):
        choose(False)
        return "break"

    def on_enter(_event=None):
        choose(True)
        return "break"

    def refresh_gamble_preview():
        if dialog is None or not dialog.winfo_exists():
            refresh_job["id"] = None
            return

        live_current = max(0, int(economy_state.cookies))
        live_gain = live_current
        live_loss = max(1, int(live_current * 0.5)) if live_current > 0 else 0
        post_win = live_current + live_gain
        post_loss = max(0, live_current - live_loss)

        current_var.set(f"Current cookies: {format_cookies(live_current)}")
        win_gain_var.set(f"+{format_cookies(live_gain)} cookies")
        win_after_var.set(f"After roll: {format_cookies(post_win)}")
        lose_amount_var.set(f"-{format_cookies(live_loss)} cookies")
        lose_after_var.set(f"After roll: {format_cookies(post_loss)}")

        if live_current > 0:
            roll_text_var.set(
                f"Roll 50/50 (+{format_cookies(live_gain)} / -{format_cookies(live_loss)})"
            )
            hint_var.set("Tip: only roll if you can handle the loss.")
            try:
                roll_btn.config(state="normal")
            except Exception:
                pass
        else:
            roll_text_var.set("Roll 50/50 (need cookies to bet)")
            hint_var.set("You currently have 0 cookies, so you cannot roll.")
            try:
                roll_btn.config(state="disabled")
            except Exception:
                pass

        try:
            refresh_job["id"] = dialog.after(250, refresh_gamble_preview)
        except Exception:
            refresh_job["id"] = None

    dialog.bind("<Escape>", on_escape)
    dialog.bind("<Return>", on_enter)
    _center_toplevel_to_parent(dialog, width=610, height=320, parent=host)
    refresh_gamble_preview()

    try:
        dialog.grab_set()
    except Exception:
        pass
    try:
        roll_btn.focus_set()
    except Exception:
        pass
    try:
        dialog.wait_window()
    except Exception:
        pass
    return bool(result["accepted"])


def open_rift_event_choice_modal(event_payload):
    host = root
    payload = event_payload if isinstance(event_payload, dict) else {}
    choices = list(payload.get("choices", []))
    if not choices:
        return None

    result = {"choice": None}
    dialog = tk.Toplevel(host)
    apply_standard_modal_shell(dialog)
    dialog.title("Rift Event")
    dialog.transient(host)
    dialog.resizable(False, False)

    shell = tk.Frame(
        dialog,
        bg="#09051a",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#581c87",
    )
    shell.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

    tk.Frame(shell, bg="#7c3aed", height=4).pack(fill=tk.X, side=tk.TOP)

    header = tk.Frame(shell, bg="#09051a")
    header.pack(fill=tk.X, padx=14, pady=(10, 4))
    tk.Label(
        header,
        text=str(payload.get("icon", "🌀")),
        font=("Segoe UI Emoji", 18),
        bg="#09051a",
        fg="#f5f3ff",
    ).pack(side=tk.LEFT)
    tk.Label(
        header,
        text=str(payload.get("title", "Rift Event")),
        font=("Segoe UI", 13, "bold"),
        bg="#09051a",
        fg="#e9d5ff",
        anchor="w",
    ).pack(side=tk.LEFT, padx=(8, 0))

    tk.Label(
        shell,
        text=str(payload.get("subtitle", "The Paradox Dimension is unstable.")),
        font=("Segoe UI", 9, "bold"),
        bg="#09051a",
        fg="#c4b5fd",
        anchor="w",
        justify=tk.LEFT,
        wraplength=640,
    ).pack(fill=tk.X, padx=14, pady=(0, 3))

    tk.Label(
        shell,
        text=str(payload.get("description", "")),
        font=("Segoe UI", 10),
        bg="#09051a",
        fg="#ddd6fe",
        anchor="w",
        justify=tk.LEFT,
        wraplength=640,
    ).pack(fill=tk.X, padx=14, pady=(0, 10))

    tk.Label(
        shell,
        text=f"Chrono Shards: {format_chrono_shards(chrono_shards)}",
        font=("Segoe UI", 10, "bold"),
        bg="#09051a",
        fg="#d8b4fe",
        anchor="w",
    ).pack(fill=tk.X, padx=14, pady=(0, 10))

    choices_row = tk.Frame(shell, bg="#09051a")
    choices_row.pack(fill=tk.X, padx=14, pady=(0, 12))
    choices_row.grid_columnconfigure(0, weight=1)
    choices_row.grid_columnconfigure(1, weight=1)

    def choose(choice_key):
        result["choice"] = choice_key
        try:
            dialog.grab_release()
        except Exception:
            pass
        try:
            dialog.destroy()
        except Exception:
            pass

    for idx, choice in enumerate(choices[:2]):
        card_bg = str(choice.get("card_bg", "#1e1b4b"))
        border = str(choice.get("border", "#7c3aed"))
        title_fg = str(choice.get("title_fg", "#e9d5ff"))
        detail_fg = str(choice.get("detail_fg", "#c4b5fd"))
        button_label = str(choice.get("button", "Choose"))
        normal_bg = str(choice.get("normal_bg", "#ddd6fe"))
        hover_bg = str(choice.get("hover_bg", "#c4b5fd"))
        choice_key = str(choice.get("key", f"choice_{idx}"))

        option_card = tk.Frame(
            choices_row,
            bg=card_bg,
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=border,
        )
        option_card.grid(row=0, column=idx, sticky="nsew", padx=(0, 6) if idx == 0 else (6, 0))

        tk.Label(
            option_card,
            text=str(choice.get("title", f"Choice {idx + 1}")),
            font=("Segoe UI", 10, "bold"),
            bg=card_bg,
            fg=title_fg,
            anchor="w",
            justify=tk.LEFT,
            wraplength=290,
        ).pack(fill=tk.X, padx=10, pady=(9, 4))
        tk.Label(
            option_card,
            text=str(choice.get("detail", "")),
            font=("Segoe UI", 9),
            bg=card_bg,
            fg=detail_fg,
            anchor="w",
            justify=tk.LEFT,
            wraplength=290,
        ).pack(fill=tk.X, padx=10, pady=(0, 8))

        choose_btn = tk.Button(
            option_card,
            text=button_label,
            command=lambda ck=choice_key: choose(ck),
            width=20,
        )
        style_action_button(choose_btn, normal_bg=normal_bg, hover_bg=hover_bg)
        choose_btn.pack(anchor="e", padx=10, pady=(0, 10))

    footer = tk.Frame(shell, bg="#09051a")
    footer.pack(fill=tk.X, padx=14, pady=(0, 10))
    skip_btn = tk.Button(footer, text="Skip Event", width=12, command=lambda: choose(None))
    style_action_button(skip_btn, normal_bg="#e2e8f0", hover_bg="#cbd5e1")
    skip_btn.pack(side=tk.RIGHT)

    dialog.protocol("WM_DELETE_WINDOW", lambda: choose(None))
    dialog.bind("<Escape>", lambda _event=None: (choose(None), "break")[1])
    dialog.bind("<Return>", lambda _event=None: (choose(str(choices[0].get("key", "choice_0"))), "break")[1])
    _center_toplevel_to_parent(dialog, width=700, height=360, parent=host)

    try:
        dialog.grab_set()
    except Exception:
        pass
    try:
        dialog.wait_window()
    except Exception:
        pass
    return result["choice"]


def _cancel_achievement_toast_job():
    global achievement_toast_job
    if achievement_toast_job is None:
        return
    try:
        root.after_cancel(achievement_toast_job)
    except Exception:
        pass
    achievement_toast_job = None


def _destroy_achievement_toast():
    global achievement_toast_window
    _cancel_achievement_toast_job()
    if achievement_toast_window is not None:
        try:
            if achievement_toast_window.winfo_exists():
                achievement_toast_window.destroy()
        except Exception:
            pass
    achievement_toast_window = None


def _cancel_level_up_overlay_job():
    global level_up_overlay_job
    if level_up_overlay_job is None:
        return
    try:
        root.after_cancel(level_up_overlay_job)
    except Exception:
        pass
    level_up_overlay_job = None


def _destroy_level_up_overlay():
    global level_up_overlay_window
    _cancel_level_up_overlay_job()
    if level_up_overlay_window is not None:
        try:
            if level_up_overlay_window.winfo_exists():
                level_up_overlay_window.destroy()
        except Exception:
            pass
    level_up_overlay_window = None


def _level_up_overlay_target_geometry(width, height):
    try:
        root.update_idletasks()
    except Exception:
        pass
    try:
        base_x = int(root.winfo_rootx())
        base_y = int(root.winfo_rooty())
        root_w = max(width + 40, int(root.winfo_width()))
        root_h = max(height + 40, int(root.winfo_height()))
        target_x = base_x + max(0, (root_w - width) // 2)
        target_y = base_y + max(12, int(root_h * 0.14))
    except Exception:
        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        target_x = max(10, (screen_w - width) // 2)
        target_y = max(18, int(screen_h * 0.16))
    return max(10, target_x), max(10, target_y)


def _show_next_level_up_overlay():
    global level_up_overlay_window, level_up_overlay_job
    if level_up_overlay_window is not None:
        try:
            if level_up_overlay_window.winfo_exists():
                return
        except Exception:
            pass
        level_up_overlay_window = None

    if not level_up_overlay_queue:
        return

    payload = dict(level_up_overlay_queue.popleft())
    level_num = int(payload.get("level", 0))
    preview = str(payload.get("preview", "Rewards granted.")).strip() or "Rewards granted."

    width = 520
    height = 142
    target_x, target_y = _level_up_overlay_target_geometry(width, height)
    start_y = target_y + 44

    overlay = tk.Toplevel(root)
    level_up_overlay_window = overlay
    overlay.overrideredirect(True)
    try:
        overlay.attributes("-topmost", True)
    except Exception:
        pass
    try:
        overlay.attributes("-alpha", 0.0)
    except Exception:
        pass
    overlay.configure(bg=TOAST_FRAME_BG)
    overlay.geometry(f"{width}x{height}+{target_x}+{start_y}")

    outer = tk.Frame(overlay, bg=TOAST_FRAME_BG, highlightthickness=1, highlightbackground="#f59e0b")
    outer.pack(fill=tk.BOTH, expand=True)

    accent = tk.Frame(outer, bg="#f59e0b", height=4)
    accent.pack(fill=tk.X, side=tk.TOP)

    content = tk.Frame(outer, bg=TOAST_BG)
    content.pack(fill=tk.BOTH, expand=True)

    header = tk.Label(
        content,
        text="LEVEL UP!",
        font=("Segoe UI", 11, "bold"),
        fg="#fde68a",
        bg=TOAST_BG,
        anchor="center",
    )
    header.pack(fill=tk.X, pady=(8, 1))

    title = tk.Label(
        content,
        text=f"Reached Level {level_num}",
        font=("Segoe UI", 17, "bold"),
        fg="#f8fafc",
        bg=TOAST_BG,
        anchor="center",
    )
    title.pack(fill=tk.X, pady=(0, 2))

    details = tk.Label(
        content,
        text=preview,
        font=("Segoe UI", 9),
        fg="#dbeafe",
        bg=TOAST_BG,
        anchor="center",
        justify=tk.CENTER,
        wraplength=width - 36,
    )
    details.pack(fill=tk.X, padx=18, pady=(0, 8))

    def animate_in(step=0, total_steps=16):
        global level_up_overlay_job
        if level_up_overlay_window is None or not level_up_overlay_window.winfo_exists():
            level_up_overlay_job = None
            return
        ratio = min(1.0, step / float(max(1, total_steps)))
        ease = 1.0 - ((1.0 - ratio) ** 2)
        current_y = int(round(start_y + ((target_y - start_y) * ease)))
        level_up_overlay_window.geometry(f"{width}x{height}+{target_x}+{current_y}")
        try:
            level_up_overlay_window.attributes("-alpha", min(0.97, 0.06 + (0.91 * ease)))
        except Exception:
            pass
        if step < total_steps:
            level_up_overlay_job = root.after(16, animate_in, step + 1, total_steps)
            return
        level_up_overlay_job = root.after(1600, animate_out)

    def animate_out(step=0, total_steps=12):
        global level_up_overlay_job
        if level_up_overlay_window is None or not level_up_overlay_window.winfo_exists():
            level_up_overlay_job = None
            _show_next_level_up_overlay()
            return
        ratio = min(1.0, step / float(max(1, total_steps)))
        current_y = int(round(target_y - (26 * ratio)))
        level_up_overlay_window.geometry(f"{width}x{height}+{target_x}+{current_y}")
        try:
            level_up_overlay_window.attributes("-alpha", max(0.0, 0.97 * (1.0 - ratio)))
        except Exception:
            pass
        if step < total_steps:
            level_up_overlay_job = root.after(16, animate_out, step + 1, total_steps)
            return
        _destroy_level_up_overlay()
        _show_next_level_up_overlay()

    animate_in()


def _achievement_toast_target_geometry(width, height):
    try:
        root.update_idletasks()
    except Exception:
        pass

    margin_x = 18
    margin_y = 52
    try:
        base_x = int(root.winfo_rootx())
        base_y = int(root.winfo_rooty())
        root_w = max(width + margin_x + 10, int(root.winfo_width()))
        root_h = max(height + margin_y + 10, int(root.winfo_height()))
        target_x = base_x + root_w - width - margin_x
        target_y = base_y + root_h - height - margin_y
    except Exception:
        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        target_x = screen_w - width - margin_x
        target_y = screen_h - height - margin_y

    target_x = max(10, target_x)
    target_y = max(10, target_y)
    return target_x, target_y


def _show_next_achievement_toast():
    global achievement_toast_window, achievement_toast_job
    if achievement_toast_window is not None:
        try:
            if achievement_toast_window.winfo_exists():
                return
        except Exception:
            pass
        achievement_toast_window = None

    if not achievement_toast_queue:
        return

    achievement = achievement_toast_queue.popleft()
    icon_text = str(achievement.get("icon", "🏆"))
    title_text = str(achievement.get("name", "Achievement"))
    desc_text = str(achievement.get("description", "Unlocked"))
    header_text = str(achievement.get("header", "Achievement Unlocked"))
    header_fg = str(achievement.get("header_fg", "#86efac"))
    accent_color = str(achievement.get("accent", "#22c55e"))
    toast_kind = str(achievement.get("toast_kind", "achievement")).strip().lower()
    is_event_toast = toast_kind == "event"

    def _mix_hex(color_a, color_b, ratio):
        t = max(0.0, min(1.0, float(ratio)))
        try:
            return _blend_color(color_a, color_b, t)
        except Exception:
            return color_a

    width = 370
    height = 112
    target_x, target_y = _achievement_toast_target_geometry(width, height)
    start_x = target_x + 48

    toast = tk.Toplevel(root)
    achievement_toast_window = toast
    toast.overrideredirect(True)
    try:
        toast.attributes("-topmost", True)
    except Exception:
        pass
    try:
        toast.attributes("-alpha", 0.0)
    except Exception:
        pass
    toast.configure(bg=TOAST_FRAME_BG)
    toast.geometry(f"{width}x{height}+{start_x}+{target_y}")

    outer = tk.Frame(
        toast,
        bg=TOAST_FRAME_BG,
        highlightthickness=1,
        highlightbackground=(accent_color if is_event_toast else TOAST_BORDER),
    )
    outer.pack(fill=tk.BOTH, expand=True)

    accent = tk.Frame(outer, bg=accent_color, width=6)
    accent.pack(side=tk.LEFT, fill=tk.Y)

    content = tk.Frame(outer, bg=TOAST_BG)
    content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    header = tk.Label(
        content,
        text=header_text,
        font=("Segoe UI", 9, "bold"),
        fg=header_fg,
        bg=TOAST_BG,
        anchor="w",
    )
    header.pack(anchor="w", padx=10, pady=(8, 2))

    body = tk.Frame(content, bg=TOAST_BG)
    body.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

    icon_label = tk.Label(
        body,
        text=icon_text,
        font=("Segoe UI Emoji", 24),
        fg="#f8fafc",
        bg=TOAST_BG,
        width=2,
        anchor="center",
    )
    icon_label.pack(side=tk.LEFT, anchor="n")

    text_col = tk.Frame(body, bg=TOAST_BG)
    text_col.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0))

    name_label = tk.Label(
        text_col,
        text=title_text,
        font=("Segoe UI", 11, "bold"),
        fg="#f8fafc",
        bg=TOAST_BG,
        anchor="w",
        justify=tk.LEFT,
    )
    name_label.pack(anchor="w")

    desc_label = tk.Label(
        text_col,
        text=desc_text,
        font=("Segoe UI", 9),
        fg="#cbd5e1",
        bg=TOAST_BG,
        anchor="w",
        justify=tk.LEFT,
        wraplength=280,
    )
    desc_label.pack(anchor="w", pady=(2, 0))

    def animate_in(step=0, total_steps=12):
        global achievement_toast_job
        if achievement_toast_window is None or not achievement_toast_window.winfo_exists():
            achievement_toast_job = None
            return
        ratio = min(1.0, float(step) / float(max(1, total_steps)))
        ease = 1.0 - ((1.0 - ratio) * (1.0 - ratio))
        current_x = int(start_x + ((target_x - start_x) * ease))
        try:
            achievement_toast_window.geometry(f"{width}x{height}+{current_x}+{target_y}")
        except Exception:
            pass
        try:
            achievement_toast_window.attributes("-alpha", min(0.98, 0.1 + (0.88 * ease)))
        except Exception:
            pass

        icon_pop = 1.0 + (0.22 * math.sin(min(1.0, ratio) * math.pi))
        icon_font_size = max(20, int(round(22 * icon_pop)))
        try:
            icon_label.config(font=("Segoe UI Emoji", icon_font_size))
        except Exception:
            pass

        if is_event_toast:
            pulse = 0.5 + (0.5 * math.sin((step + 1) * 0.55))
            pulse_color = _mix_hex(accent_color, "#ffffff", 0.16 * pulse)
            try:
                accent.config(bg=pulse_color)
                outer.config(highlightbackground=pulse_color)
            except Exception:
                pass

        if step < total_steps:
            achievement_toast_job = root.after(16, animate_in, step + 1, total_steps)
            return
        achievement_toast_job = root.after(3000, animate_out)

    def animate_out(step=0, total_steps=10):
        global achievement_toast_job, achievement_toast_window
        if achievement_toast_window is None or not achievement_toast_window.winfo_exists():
            achievement_toast_job = None
            achievement_toast_window = None
            _show_next_achievement_toast()
            return
        ratio = min(1.0, float(step) / float(max(1, total_steps)))
        ease = ratio * ratio
        end_x = target_x + 56
        current_x = int(target_x + ((end_x - target_x) * ease))
        try:
            achievement_toast_window.geometry(f"{width}x{height}+{current_x}+{target_y}")
        except Exception:
            pass
        try:
            achievement_toast_window.attributes("-alpha", max(0.0, 0.98 * (1.0 - ratio)))
        except Exception:
            pass
        icon_pop = 1.0 + (0.12 * (1.0 - ratio))
        icon_font_size = max(18, int(round(22 * icon_pop)))
        try:
            icon_label.config(font=("Segoe UI Emoji", icon_font_size))
        except Exception:
            pass
        if is_event_toast:
            pulse = 1.0 - ratio
            pulse_color = _mix_hex(accent_color, "#ffffff", 0.12 * pulse)
            try:
                accent.config(bg=pulse_color)
                outer.config(highlightbackground=pulse_color)
            except Exception:
                pass
        if step < total_steps:
            achievement_toast_job = root.after(16, animate_out, step + 1, total_steps)
            return
        _destroy_achievement_toast()
        _show_next_achievement_toast()

    animate_in()


def queue_achievement_toast(achievement):
    achievement_toast_queue.append(
        {
            "icon": achievement.get("icon", "🏆"),
            "name": achievement.get("name", "Achievement"),
            "description": achievement.get("description", ""),
            "header": "Achievement Unlocked",
            "header_fg": "#86efac",
            "accent": "#22c55e",
            "toast_kind": "achievement",
        }
    )
    _track_runtime_queue_watermarks()
    _show_next_achievement_toast()


def queue_random_event_toast(name, description, icon="🎲", accent="#38bdf8", header_fg="#7dd3fc"):
    achievement_toast_queue.append(
        {
            "icon": icon,
            "name": str(name),
            "description": str(description),
            "header": "Random Event",
            "header_fg": header_fg,
            "accent": accent,
            "toast_kind": "event",
        }
    )
    _track_runtime_queue_watermarks()
    _show_next_achievement_toast()


def queue_level_up_toast(level_num, reward_lines):
    """Show a non-blocking, polished level-up toast."""
    rewards = [str(line).strip() for line in (reward_lines or []) if str(line).strip()]
    if rewards:
        preview = " | ".join(rewards[:2])
        if len(rewards) > 2:
            preview += f" | +{len(rewards) - 2} more"
    else:
        preview = "Rewards granted."

    achievement_toast_queue.append(
        {
            "icon": "⭐",
            "name": f"Reached Level {int(level_num)}",
            "description": preview,
            "header": "Level Up!",
            "header_fg": "#fde68a",
            "accent": "#f59e0b",
            "toast_kind": "level",
        }
    )
    _track_runtime_queue_watermarks()
    _show_next_achievement_toast()
    level_up_overlay_queue.append(
        {
            "level": int(level_num),
            "preview": preview,
        }
    )
    _track_runtime_queue_watermarks()
    _show_next_level_up_overlay()


def queue_level_reward_toast(name, description, icon="🎁", accent="#22c55e", header_fg="#86efac"):
    achievement_toast_queue.append(
        {
            "icon": str(icon),
            "name": str(name),
            "description": str(description),
            "header": "Level Reward",
            "header_fg": str(header_fg),
            "accent": str(accent),
            "toast_kind": "level_reward",
        }
    )
    _track_runtime_queue_watermarks()
    _show_next_achievement_toast()


def play_level_up_celebration(level_num):
    """Visual celebration for level up without interrupting gameplay."""
    trigger_xp_pulse(1.0)
    if not effects_enabled:
        return
    origin_x, origin_y, side_hint = get_effect_origin()
    xp_origin_x, xp_origin_y = origin_x, origin_y
    try:
        if effects_canvas is not None and effects_canvas.winfo_exists() and xp_bar is not None and xp_bar.winfo_exists():
            xp_origin_x = (
                xp_bar.winfo_rootx()
                + (xp_bar.winfo_width() / 2)
                - effects_canvas.winfo_rootx()
            )
            xp_origin_y = (
                xp_bar.winfo_rooty()
                + (xp_bar.winfo_height() / 2)
                - effects_canvas.winfo_rooty()
            )
    except Exception:
        xp_origin_x, xp_origin_y = origin_x, origin_y

    for _ in range(3):
        spread_x = xp_origin_x + random.uniform(-30, 30)
        spread_y = xp_origin_y + random.uniform(-18, 18)
        spawn_click_burst(is_crit=True, origin=(spread_x, spread_y))
    _spawn_xp_streaks((xp_origin_x, xp_origin_y), count=18)

    for _ in range(2):
        spread_x = origin_x + random.uniform(-20, 20)
        spread_y = origin_y + random.uniform(-20, 20)
        spawn_click_burst(is_crit=True, origin=(spread_x, spread_y))

    play_crit_flash(origin=(xp_origin_x, xp_origin_y), side_hint=side_hint)

def _clamp01(value):
    return max(0.0, min(1.0, float(value)))

def _blend_color(color_a, color_b, mix):
    """Blend two #RRGGBB colors by mix in [0,1]."""
    t = _clamp01(mix)
    r1, g1, b1 = int(color_a[1:3], 16), int(color_a[3:5], 16), int(color_a[5:7], 16)
    r2, g2, b2 = int(color_b[1:3], 16), int(color_b[3:5], 16), int(color_b[5:7], 16)
    r = int(r1 + (r2 - r1) * t)
    g = int(g1 + (g2 - g1) * t)
    b = int(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def _gradient_color(colors, t):
    if not colors:
        return "#ffffff"
    if len(colors) == 1:
        return colors[0]
    ratio = _clamp01(t) * (len(colors) - 1)
    index = int(ratio)
    if index >= len(colors) - 1:
        return colors[-1]
    local_mix = ratio - index
    return _blend_color(colors[index], colors[index + 1], local_mix)


def _paint_power_meter(canvas, fill_id, label_id, ratio, color_a, color_b):
    if canvas is None or not canvas.winfo_exists():
        return
    try:
        width = max(2, int(canvas.winfo_width()))
        height = max(2, int(canvas.winfo_height()))
    except Exception:
        return

    clamped = _clamp01(ratio)
    fill_px = max(1, int(round((width - 2) * clamped)))
    fill_color = _blend_color(color_a, color_b, clamped)
    glow_color = _blend_color("#0f172a", "#ffffff", min(1.0, 0.2 + (clamped * 0.55)))

    try:
        canvas.coords(fill_id, 1, 1, fill_px, height - 1)
        canvas.itemconfig(fill_id, fill=fill_color)
        canvas.itemconfig(label_id, text=f"{int(round(clamped * 100))}%", fill=glow_color)
        canvas.coords(label_id, 7, max(2, height // 2))
    except Exception:
        pass


def refresh_click_power_card(now_ts=None):
    momentum_ratio = get_momentum_ratio()
    momentum_click_bonus_pct = MOMENTUM_CLICK_BONUS_MAX * momentum_ratio * 100.0
    momentum_passive_bonus_pct = MOMENTUM_PASSIVE_BONUS_MAX * momentum_ratio * 100.0
    momentum_status_var.set(
        f"+{momentum_click_bonus_pct:.0f}% click | +{momentum_passive_bonus_pct:.0f}% passive"
    )

    _paint_power_meter(
        momentum_meter_canvas,
        momentum_meter_fill_id,
        momentum_meter_label_id,
        momentum_ratio,
        "#06b6d4",
        "#2563eb",
    )


def _fit_image_cover(image, target_w, target_h):
    """Resize image to cover target area without distortion, then center-crop."""
    if image is None:
        return None
    target_w = max(1, int(target_w))
    target_h = max(1, int(target_h))
    src_w, src_h = image.size
    if src_w <= 0 or src_h <= 0:
        return image.copy()

    scale = max(target_w / float(src_w), target_h / float(src_h))
    resized_w = max(target_w, int(round(src_w * scale)))
    resized_h = max(target_h, int(round(src_h * scale)))
    resized = image.resize((resized_w, resized_h), Image.Resampling.LANCZOS)

    left = max(0, (resized_w - target_w) // 2)
    top = max(0, (resized_h - target_h) // 2)
    right = left + target_w
    bottom = top + target_h
    return resized.crop((left, top, right, bottom))


def _render_widget_background_from_source(source_image, widget, extra_padding=0, fallback_size=(620, 760)):
    """Render background segment for a widget from a root-aligned stretched image."""
    if source_image is None or widget is None:
        return None
    try:
        root.update_idletasks()
    except Exception:
        pass

    try:
        root_w = max(1, int(root.winfo_width()))
        root_h = max(1, int(root.winfo_height()))
    except Exception:
        root_w, root_h = 980, 860

    try:
        widget_w = max(1, int(widget.winfo_width()))
        widget_h = max(1, int(widget.winfo_height()))
    except Exception:
        widget_w, widget_h = fallback_size

    if widget_w <= 40:
        widget_w = max(1, int(fallback_size[0]))
    if widget_h <= 40:
        widget_h = max(1, int(fallback_size[1]))

    pad = max(0, int(extra_padding))
    target_w = widget_w + (pad * 2)
    target_h = widget_h + (pad * 2)

    source_w, source_h = source_image.size
    if source_w <= 0 or source_h <= 0:
        return source_image.copy()

    stretched_root = source_image.resize((root_w, root_h), Image.Resampling.LANCZOS)

    try:
        widget_x = int(widget.winfo_rootx() - root.winfo_rootx()) - pad
        widget_y = int(widget.winfo_rooty() - root.winfo_rooty()) - pad
    except Exception:
        widget_x = -pad
        widget_y = -pad

    crop_x0 = widget_x
    crop_y0 = widget_y
    crop_x1 = crop_x0 + target_w
    crop_y1 = crop_y0 + target_h

    fill_rgb = _tk_color_to_rgb_tuple(root.cget("bg"))
    patch = Image.new("RGB", (target_w, target_h), fill_rgb)

    src_x0 = max(0, crop_x0)
    src_y0 = max(0, crop_y0)
    src_x1 = min(root_w, crop_x1)
    src_y1 = min(root_h, crop_y1)
    if src_x1 > src_x0 and src_y1 > src_y0:
        try:
            crop = stretched_root.crop((src_x0, src_y0, src_x1, src_y1))
            patch.paste(crop, (src_x0 - crop_x0, src_y0 - crop_y0))
        except Exception:
            pass
    return patch


def _delete_canvas_item(item_id):
    if item_id is None or effects_canvas is None or not effects_canvas.winfo_exists():
        return
    try:
        effects_canvas.delete(item_id)
    except Exception:
        pass


def trim_vfx_buffers():
    global effects_particles, floating_text_effects
    quality = get_dynamic_vfx_quality()
    particle_cap = max(80, int(round(MAX_EFFECT_PARTICLES * (0.45 + (0.55 * quality)))))
    text_cap = max(8, int(round(MAX_FLOATING_TEXTS * (0.50 + (0.50 * quality)))))
    while len(effects_particles) > particle_cap:
        stale = effects_particles.popleft()
        _delete_canvas_item(stale.get("id"))
    while len(floating_text_effects) > text_cap:
        stale = floating_text_effects.popleft()
        _delete_canvas_item(stale.get("id"))
        _delete_canvas_item(stale.get("shadow_id"))
        _delete_canvas_item(stale.get("badge_id"))
        _delete_canvas_item(stale.get("badge_shadow_id"))


def clamp_canvas_item_inside(item_id, padding=8):
    """Move a canvas item back inside bounds; return applied (dx, dy)."""
    if effects_canvas is None or not effects_canvas.winfo_exists():
        return 0.0, 0.0
    bbox = effects_canvas.bbox(item_id)
    if not bbox:
        return 0.0, 0.0

    x0, y0, x1, y1 = bbox
    canvas_width = max(1, effects_canvas.winfo_width())
    canvas_height = max(1, effects_canvas.winfo_height())
    dx = 0.0
    dy = 0.0

    if x0 < padding:
        dx = padding - x0
    elif x1 > (canvas_width - padding):
        dx = (canvas_width - padding) - x1

    if y0 < padding:
        dy = padding - y0
    elif y1 > (canvas_height - padding):
        dy = (canvas_height - padding) - y1

    if dx or dy:
        effects_canvas.move(item_id, dx, dy)
    return dx, dy

def get_theme_particle_colors():
    base_colors = THEME_PARTICLE_COLORS.get(current_background, ["#bfdbfe", "#93c5fd", "#c7d2fe"])
    return list(_dimension_vfx_palette("ambient_particles", base_colors))


def _dimension_vfx_palette(key, fallback):
    if _active_dimension_id() == CHRONO_RIFT_ID:
        override = PARADOX_VFX_PALETTES.get(str(key))
        if override:
            return override
    return fallback


def update_effects_canvas_bg():
    """Best-effort transparent background for the VFX canvas."""
    if effects_canvas is None or not effects_canvas.winfo_exists():
        return
    try:
        effects_canvas.config(bg="systemTransparent")
        return
    except Exception:
        pass
    try:
        effects_canvas.config(bg=left_panel.cget("bg"))
    except Exception:
        pass


def _tk_color_to_rgb_tuple(color):
    try:
        r16, g16, b16 = root.winfo_rgb(color)
        return (r16 // 256, g16 // 256, b16 // 256)
    except Exception:
        return (16, 24, 39)


def _sample_background_color_under_widget(widget):
    if widget is None or not widget.winfo_exists():
        return None

    has_bg_image = (
        background_image_pil is not None
        and hasattr(left_panel, "bg_label")
        and left_panel.bg_label.winfo_exists()
    )
    if not has_bg_image:
        return None

    try:
        widget.update_idletasks()
        widget_w = max(1, int(widget.winfo_width()))
        widget_h = max(1, int(widget.winfo_height()))
        widget_x = int(widget.winfo_rootx() - left_panel.winfo_rootx())
        widget_y = int(widget.winfo_rooty() - left_panel.winfo_rooty())
        bg_x = int(left_panel.bg_label.winfo_x())
        bg_y = int(left_panel.bg_label.winfo_y())
        img_w, img_h = background_image_pil.size
    except Exception:
        return None

    source_x = widget_x - bg_x
    source_y = widget_y - bg_y
    src_x0 = max(0, source_x)
    src_y0 = max(0, source_y)
    src_x1 = min(img_w, source_x + widget_w)
    src_y1 = min(img_h, source_y + widget_h)
    if src_x1 <= src_x0 or src_y1 <= src_y0:
        return None

    try:
        crop = background_image_pil.crop((src_x0, src_y0, src_x1, src_y1))
        avg = crop.resize((1, 1), Image.Resampling.BILINEAR).getpixel((0, 0))
    except Exception:
        return None

    if isinstance(avg, tuple):
        if len(avg) >= 3:
            r, g, b = int(avg[0]), int(avg[1]), int(avg[2])
        else:
            v = int(avg[0])
            r = g = b = v
    else:
        v = int(avg)
        r = g = b = v

    return f"#{r:02x}{g:02x}{b:02x}"


def _refresh_cookie_button_background():
    btn = globals().get("button")
    if btn is None or not btn.winfo_exists():
        return
    bg_color = left_panel.cget("bg")
    sampled_color = _sample_background_color_under_widget(btn)
    if sampled_color:
        bg_color = sampled_color
    try:
        btn.config(bg=bg_color, activebackground=bg_color, highlightbackground=bg_color)
    except Exception:
        pass


def refresh_effects_canvas_backdrop(force=False):
    """Paint background image slice under VFX canvas to fake transparency on unsupported Tk builds."""
    global effects_backdrop_item_id, effects_backdrop_photo, effects_backdrop_key, effects_backdrop_retry_job
    if effects_canvas is None or not effects_canvas.winfo_exists():
        return
    if not effects_canvas.winfo_ismapped():
        if effects_backdrop_retry_job is None:
            try:
                effects_backdrop_retry_job = root.after(50, _retry_effects_backdrop_refresh)
            except Exception:
                effects_backdrop_retry_job = None
        return
    if effects_backdrop_retry_job is not None:
        try:
            root.after_cancel(effects_backdrop_retry_job)
        except Exception:
            pass
        effects_backdrop_retry_job = None

    base_source = background_source_pil or background_image_pil
    has_bg_image = base_source is not None
    if not has_bg_image:
        if effects_backdrop_item_id is not None:
            _delete_canvas_item(effects_backdrop_item_id)
            effects_backdrop_item_id = None
        effects_backdrop_photo = None
        effects_backdrop_key = None
        return

    try:
        canvas_w = max(1, int(effects_canvas.winfo_width()))
        canvas_h = max(1, int(effects_canvas.winfo_height()))
        canvas_x = int(effects_canvas.winfo_x())
        canvas_y = int(effects_canvas.winfo_y())
        img_w, img_h = base_source.size
        has_bg_label = hasattr(left_panel, "bg_label") and left_panel.bg_label.winfo_exists()
        bg_x = int(left_panel.bg_label.winfo_x()) if has_bg_label else 0
        bg_y = int(left_panel.bg_label.winfo_y()) if has_bg_label else 0
        root_w = max(1, int(root.winfo_width()))
        root_h = max(1, int(root.winfo_height()))
    except Exception:
        return

    source_x = canvas_x - bg_x
    source_y = canvas_y - bg_y
    cache_key = (
        current_background,
        canvas_w,
        canvas_h,
        canvas_x,
        canvas_y,
        root_w,
        root_h,
        img_w,
        img_h,
        bg_x,
        bg_y,
    )
    if not force and cache_key == effects_backdrop_key:
        return

    patch = _render_widget_background_from_source(
        base_source,
        effects_canvas,
        fallback_size=(canvas_w, canvas_h),
    )
    if patch is None:
        patch = Image.new("RGB", (canvas_w, canvas_h), _tk_color_to_rgb_tuple(left_panel.cget("bg")))

    if patch.size != (canvas_w, canvas_h):
        patch = patch.resize((canvas_w, canvas_h), Image.Resampling.LANCZOS)

    effects_backdrop_photo = ImageTk.PhotoImage(patch)
    if effects_backdrop_item_id is None:
        effects_backdrop_item_id = effects_canvas.create_image(
            0, 0, image=effects_backdrop_photo, anchor="nw"
        )
    else:
        try:
            effects_canvas.itemconfig(effects_backdrop_item_id, image=effects_backdrop_photo)
            effects_canvas.coords(effects_backdrop_item_id, 0, 0)
        except Exception:
            effects_backdrop_item_id = effects_canvas.create_image(
                0, 0, image=effects_backdrop_photo, anchor="nw"
            )

    try:
        effects_canvas.tag_lower(effects_backdrop_item_id)
    except Exception:
        pass
    effects_backdrop_key = cache_key


def _retry_effects_backdrop_refresh():
    global effects_backdrop_retry_job
    effects_backdrop_retry_job = None
    try:
        refresh_effects_canvas_backdrop(force=True)
    except Exception:
        pass


def refresh_root_backdrop(force=False):
    """Render a root-level backdrop segment from the current background image source."""
    global root_backdrop_photo
    base_source = background_source_pil or background_image_pil
    label_widget = getattr(root, "bg_backdrop_label", None)

    if base_source is None:
        if label_widget is not None and label_widget.winfo_exists():
            try:
                label_widget.destroy()
            except Exception:
                pass
        if hasattr(root, "_bg_backdrop_key"):
            try:
                delattr(root, "_bg_backdrop_key")
            except Exception:
                pass
        root_backdrop_photo = None
        return

    try:
        root.update_idletasks()
        root_w = max(1, int(root.winfo_width()))
        root_h = max(1, int(root.winfo_height()))
        src_w, src_h = base_source.size
    except Exception:
        return

    cache_key = (current_background, root_w, root_h, src_w, src_h)
    if (
        not force
        and label_widget is not None
        and label_widget.winfo_exists()
        and getattr(root, "_bg_backdrop_key", None) == cache_key
    ):
        return

    patch = _render_widget_background_from_source(
        base_source,
        root,
        fallback_size=(root_w, root_h),
    )
    if patch is None:
        patch = _fit_image_cover(base_source, root_w, root_h)
    if patch is None:
        return
    if patch.size != (root_w, root_h):
        patch = patch.resize((root_w, root_h), Image.Resampling.LANCZOS)

    root_backdrop_photo = ImageTk.PhotoImage(patch)
    if label_widget is None or not label_widget.winfo_exists():
        label_widget = tk.Label(root, borderwidth=0, highlightthickness=0)
        root.bg_backdrop_label = label_widget
    label_widget.config(image=root_backdrop_photo)
    label_widget.image = root_backdrop_photo
    label_widget.place(x=0, y=0, width=root_w, height=root_h)
    try:
        label_widget.lower()
        main_frame.lift(label_widget)
    except Exception:
        pass
    root._bg_backdrop_key = cache_key


def _clear_faux_transparent_backdrop(widget):
    if widget is None:
        return
    backdrop = getattr(widget, "_faux_backdrop_label", None)
    if backdrop is not None and backdrop.winfo_exists():
        try:
            backdrop.destroy()
        except Exception:
            pass
    for attr_name in ("_faux_backdrop_label", "_faux_backdrop_key"):
        if hasattr(widget, attr_name):
            try:
                delattr(widget, attr_name)
            except Exception:
                pass


def _refresh_faux_transparent_widget(widget, force=False):
    if widget is None or not widget.winfo_exists():
        return

    has_bg_image = (
        background_image_pil is not None
        and hasattr(left_panel, "bg_label")
        and left_panel.bg_label.winfo_exists()
    )
    if not has_bg_image:
        _clear_faux_transparent_backdrop(widget)
        return

    try:
        widget.update_idletasks()
        widget_w = max(1, int(widget.winfo_width()))
        widget_h = max(1, int(widget.winfo_height()))
        widget_x = int(widget.winfo_rootx() - left_panel.winfo_rootx())
        widget_y = int(widget.winfo_rooty() - left_panel.winfo_rooty())
        bg_x = int(left_panel.bg_label.winfo_x())
        bg_y = int(left_panel.bg_label.winfo_y())
        img_w, img_h = background_image_pil.size
    except Exception:
        return

    source_x = widget_x - bg_x
    source_y = widget_y - bg_y
    cache_key = (widget_w, widget_h, source_x, source_y, img_w, img_h)
    if not force and getattr(widget, "_faux_backdrop_key", None) == cache_key:
        return

    patch = Image.new("RGB", (widget_w, widget_h), _tk_color_to_rgb_tuple(left_panel.cget("bg")))
    src_x0 = max(0, source_x)
    src_y0 = max(0, source_y)
    src_x1 = min(img_w, source_x + widget_w)
    src_y1 = min(img_h, source_y + widget_h)

    if src_x1 > src_x0 and src_y1 > src_y0:
        try:
            crop = background_image_pil.crop((src_x0, src_y0, src_x1, src_y1))
            patch.paste(crop, (src_x0 - source_x, src_y0 - source_y))
        except Exception:
            pass

    patch_image = ImageTk.PhotoImage(patch)
    backdrop = getattr(widget, "_faux_backdrop_label", None)
    if backdrop is None or not backdrop.winfo_exists():
        backdrop = tk.Label(widget, borderwidth=0, highlightthickness=0)
        widget._faux_backdrop_label = backdrop

    backdrop.config(image=patch_image)
    backdrop.image = patch_image
    backdrop.place(x=0, y=0, width=widget_w, height=widget_h)
    backdrop.lower()
    widget._faux_backdrop_key = cache_key


def refresh_faux_transparent_backdrops(force=False):
    for widget_name in (
        "top_cards_row",
        "middle_click_area",
        "bottom_controls_dock",
        "bottom_controls_row",
        "quick_actions_card",
        "actions_row_1",
        "actions_row_2",
        "prestige_frame",
        "volume_container",
    ):
        widget = globals().get(widget_name)
        if widget is None:
            continue
        _refresh_faux_transparent_widget(widget, force=force)
    _refresh_cookie_button_background()


def _run_scheduled_faux_transparent_refresh():
    global faux_transparent_backdrop_job, faux_transparent_force_refresh
    faux_transparent_backdrop_job = None
    force = faux_transparent_force_refresh
    faux_transparent_force_refresh = False
    refresh_faux_transparent_backdrops(force=force)


def schedule_faux_transparent_refresh(force=False):
    global faux_transparent_backdrop_job, faux_transparent_force_refresh
    if force:
        faux_transparent_force_refresh = True
    if faux_transparent_backdrop_job is not None:
        return
    try:
        faux_transparent_backdrop_job = root.after(50, _run_scheduled_faux_transparent_refresh)
    except Exception:
        faux_transparent_backdrop_job = None


def ensure_effects_canvas_visible():
    if effects_canvas is None or not effects_canvas.winfo_exists():
        return
    if not effects_canvas.winfo_ismapped():
        sync_effects_canvas_position()


def hide_effects_canvas_if_idle():
    if effects_canvas is None or not effects_canvas.winfo_exists():
        return
    if effects_particles or floating_text_effects or cookie_squish_items:
        return
    if is_crit_frenzy_active() or is_festival_active() or int(bad_luck_purchases_remaining) > 0 or is_nagyapa_blessing_active():
        return
    if AMBIENT_EFFECTS_ENABLED:
        return
    try:
        effects_canvas.place_forget()
    except Exception:
        pass


def ensure_effects_canvas():
    """Create the lightweight VFX canvas near the cookie button."""
    global effects_canvas
    if effects_canvas is not None and effects_canvas.winfo_exists():
        return
    effects_canvas = tk.Canvas(
        left_panel,
        width=220,
        height=220,
        bg=left_panel.cget("bg"),
        highlightthickness=0,
        borderwidth=0
    )
    effects_canvas.place(x=0, y=0)
    update_effects_canvas_bg()
    sync_effects_canvas_position()
    start_vfx_tick()
    if AMBIENT_EFFECTS_ENABLED:
        start_ambient_particles()

def sync_effects_canvas_position():
    if effects_canvas is None or not effects_canvas.winfo_exists():
        return
    if button is None or not button.winfo_exists():
        return
    try:
        left_panel.update_idletasks()
    except Exception:
        pass

    size = max(
        int(EFFECTS_CANVAS_MIN_SIZE),
        int(button.winfo_width() + (EFFECTS_CANVAS_SIDE_PADDING_X * 2)),
        int(button.winfo_height() + (EFFECTS_CANVAS_SIDE_PADDING_Y * 2)),
    )
    center_x = (
        button.winfo_rootx()
        - left_panel.winfo_rootx()
        + (button.winfo_width() / 2)
    )
    center_y = (
        button.winfo_rooty()
        - left_panel.winfo_rooty()
        + (button.winfo_height() / 2)
    )
    pos_x = int(center_x - (size / 2))
    pos_y = int(center_y - (size / 2))

    effects_canvas.config(width=size, height=size)
    update_effects_canvas_bg()
    effects_canvas.place(x=pos_x, y=pos_y)
    refresh_effects_canvas_backdrop(force=True)

    # Keep canvas above background image but below controls.
    if hasattr(left_panel, "bg_label") and left_panel.bg_label.winfo_exists():
        try:
            effects_canvas.lift(left_panel.bg_label)
        except Exception:
            pass
    for child in left_panel.winfo_children():
        if child is effects_canvas:
            continue
        if hasattr(left_panel, "bg_label") and child is left_panel.bg_label:
            continue
        try:
            child.lift(effects_canvas)
        except Exception:
            pass


def get_effect_origin():
    """Return (x, y, side_hint) in effects-canvas coordinates."""
    if effects_canvas is None or not effects_canvas.winfo_exists():
        return 0.0, 0.0, 1

    canvas_width = max(1, effects_canvas.winfo_width())
    canvas_height = max(1, effects_canvas.winfo_height())
    default_x = canvas_width / 2
    default_y = canvas_height / 2

    if button is not None and button.winfo_exists():
        try:
            default_x = (
                button.winfo_rootx()
                + (button.winfo_width() / 2)
                - effects_canvas.winfo_rootx()
            )
            default_y = (
                button.winfo_rooty()
                + (button.winfo_height() / 2)
                - effects_canvas.winfo_rooty()
            )
        except Exception:
            pass

    origin_x = default_x
    origin_y = default_y
    try:
        pointer_x = root.winfo_pointerx()
        pointer_y = root.winfo_pointery()
        if button is not None and button.winfo_exists():
            bx0 = button.winfo_rootx()
            by0 = button.winfo_rooty()
            bx1 = bx0 + button.winfo_width()
            by1 = by0 + button.winfo_height()
            if bx0 <= pointer_x <= bx1 and by0 <= pointer_y <= by1:
                origin_x = pointer_x - effects_canvas.winfo_rootx()
                origin_y = pointer_y - effects_canvas.winfo_rooty()
    except Exception:
        pass

    origin_x = max(10.0, min(canvas_width - 10.0, origin_x))
    origin_y = max(10.0, min(canvas_height - 10.0, origin_y))
    side_hint = -1 if origin_x < default_x else 1
    return origin_x, origin_y, side_hint


def _set_canvas_item_visible(item_id, visible=True):
    if effects_canvas is None or not effects_canvas.winfo_exists() or item_id is None:
        return
    try:
        effects_canvas.itemconfig(item_id, state=(tk.NORMAL if visible else tk.HIDDEN))
    except Exception:
        pass


def _spawn_festival_confetti(count=2):
    if effects_canvas is None or not effects_canvas.winfo_exists() or not effects_enabled:
        return
    canvas_w = max(1, effects_canvas.winfo_width())
    for _ in range(max(1, int(count))):
        x = random.uniform(14.0, max(16.0, canvas_w - 14.0))
        y = random.uniform(-16.0, 12.0)
        vx = random.uniform(-0.55, 0.55)
        vy = random.uniform(1.5, 3.5)
        size = random.uniform(1.8, 3.8)
        confetti_palette = _dimension_vfx_palette(
            "festival_confetti",
            [
                ["#fef08a", "#facc15", "#f59e0b", "#ea580c"],
                ["#86efac", "#22c55e", "#16a34a", "#14532d"],
                ["#bfdbfe", "#60a5fa", "#3b82f6", "#1d4ed8"],
                ["#fbcfe8", "#f472b6", "#ec4899", "#be185d"],
            ],
        )
        confetti_colors = random.choice(confetti_palette)
        item_id = effects_canvas.create_rectangle(
            x - size,
            y - (size * 0.7),
            x + size,
            y + (size * 0.7),
            fill=confetti_colors[0],
            outline=confetti_colors[0],
            width=1,
        )
        life = random.randint(32, 52)
        effects_particles.append(
            {
                "kind": "confetti",
                "id": item_id,
                "x": x,
                "y": y,
                "vx": vx,
                "vy": vy,
                "drag": 0.994,
                "gravity": 0.06,
                "size": size,
                "height": size * random.uniform(0.6, 0.95),
                "spin_phase": random.uniform(0.0, 6.28318),
                "spin_speed": random.uniform(0.16, 0.32),
                "tilt": random.uniform(0.3, 1.2),
                "shrink": 0.992,
                "life": life,
                "max_life": life,
                "colors": confetti_colors,
            }
        )


def _spawn_xp_streaks(origin, count=14):
    if effects_canvas is None or not effects_canvas.winfo_exists() or not effects_enabled:
        return
    center_x, center_y = float(origin[0]), float(origin[1])
    for _ in range(max(4, int(count))):
        angle = random.uniform(-2.2, -0.94)
        speed = random.uniform(3.8, 7.5)
        vx = speed * math.cos(angle)
        vy = speed * math.sin(angle)
        width = random.uniform(1.6, 2.9)
        streak_palette = _dimension_vfx_palette(
            "xp_streaks",
            [
                ["#e0f2fe", "#67e8f9", "#3b82f6", "#1d4ed8"],
                ["#fef08a", "#fde047", "#f59e0b", "#ea580c"],
            ],
        )
        streak_colors = random.choice(streak_palette)
        spark_id = effects_canvas.create_line(
            center_x,
            center_y,
            center_x,
            center_y,
            fill=streak_colors[0],
            width=width,
            capstyle=tk.ROUND,
        )
        life = random.randint(13, 24)
        effects_particles.append(
            {
                "kind": "spark",
                "id": spark_id,
                "x": center_x,
                "y": center_y,
                "vx": vx,
                "vy": vy,
                "drag": 0.91,
                "gravity": -0.01,
                "size": width,
                "length": random.uniform(3.2, 5.8),
                "shrink": 0.89,
                "life": life,
                "max_life": life,
                "colors": streak_colors,
            }
        )


def _play_purchase_feedback(item_type, item_id, gain_text="", accent="#22c55e"):
    item_key = _purchase_key(item_type, item_id)
    row = economy_item_frames.get(item_key)
    if row is None or not row.winfo_exists():
        return
    if item_type == "building":
        button_widget = building_buy_buttons.get(item_id)
    else:
        button_widget = economy_upgrade_buy_buttons.get(item_id)

    base_row_bg = str(row.cget("bg"))
    if not base_row_bg.startswith("#"):
        base_row_bg = ECONOMY_CARD_BG
    base_border = str(row.cget("highlightbackground"))
    if not base_border.startswith("#"):
        base_border = UI_BORDER

    row_flash_steps = [
        _blend_color(base_row_bg, "#f0fdf4", 0.72),
        _blend_color(base_row_bg, "#dcfce7", 0.82),
        _blend_color(base_row_bg, "#bbf7d0", 0.65),
        _blend_color(base_row_bg, "#dcfce7", 0.46),
        base_row_bg,
    ]
    border_flash_steps = [
        _blend_color(base_border, accent, 0.68),
        _blend_color(base_border, accent, 0.86),
        _blend_color(base_border, accent, 0.58),
        _blend_color(base_border, accent, 0.34),
        base_border,
    ]

    def animate_row(index=0):
        if row is None or not row.winfo_exists():
            return
        idx = min(index, len(row_flash_steps) - 1)
        try:
            row.config(bg=row_flash_steps[idx], highlightbackground=border_flash_steps[idx])
            for child in row.winfo_children():
                if isinstance(child, tk.Label):
                    child.config(bg=row_flash_steps[idx])
        except Exception:
            return
        if idx + 1 < len(row_flash_steps):
            row.after(48, animate_row, idx + 1)

    animate_row(0)

    if button_widget is not None and button_widget.winfo_exists():
        button_steps = [
            _blend_color(ECONOMY_BUTTON_BG, "#bbf7d0", 0.3),
            _blend_color("#bbf7d0", "#86efac", 0.45),
            _blend_color("#86efac", "#4ade80", 0.35),
            _blend_color("#4ade80", "#86efac", 0.35),
            _blend_color("#86efac", ECONOMY_BUTTON_HOVER_BG, 0.25),
            ECONOMY_BUTTON_BG,
        ]

        def animate_button(index=0):
            if button_widget is None or not button_widget.winfo_exists():
                return
            if str(button_widget.cget("state")) != "normal":
                return
            idx = min(index, len(button_steps) - 1)
            bg = button_steps[idx]
            try:
                button_widget.config(
                    bg=bg,
                    activebackground=_blend_color(bg, "#dcfce7", 0.3),
                    highlightbackground=_blend_color("#bbf7d0", accent, 0.45),
                )
            except Exception:
                return
            if idx + 1 < len(button_steps):
                button_widget.after(40, animate_button, idx + 1)

        animate_button(0)

    if gain_text:
        try:
            pop = tk.Label(
                row,
                text=str(gain_text),
                font=("Segoe UI", 9, "bold"),
                fg="#16a34a",
                bg=base_row_bg,
                anchor="e",
            )
            pop.place(relx=1.0, x=-10, y=8, anchor="ne")
        except Exception:
            pop = None

        if pop is not None:
            popup_colors = ["#16a34a", "#22c55e", "#4ade80", "#86efac", "#bbf7d0"]

            def animate_pop(step=0):
                if pop is None or not pop.winfo_exists():
                    return
                idx = min(step, len(popup_colors) - 1)
                try:
                    pop.config(fg=popup_colors[idx], bg=str(row.cget("bg")))
                    pop.place_configure(y=8 - (step * 2))
                except Exception:
                    return
                if step < 14:
                    row.after(34, animate_pop, step + 1)
                else:
                    try:
                        pop.destroy()
                    except Exception:
                        pass

            animate_pop(0)


def _update_event_signature_vfx(frame_scale=1.0):
    global event_signature_phase, festival_confetti_spawn_budget
    if effects_canvas is None or not effects_canvas.winfo_exists():
        return
    if not effects_enabled:
        return
    ensure_effects_canvas_visible()
    refresh_effects_canvas_backdrop()

    crit_active = is_crit_frenzy_active()
    festival_active = is_festival_active()
    bad_luck_active = int(bad_luck_purchases_remaining) > 0
    blessing_active = is_nagyapa_blessing_active()
    if not (crit_active or festival_active or bad_luck_active or blessing_active):
        for key, item_ids in list(event_signature_items.items()):
            for item_id in item_ids:
                _set_canvas_item_visible(item_id, False)
        return

    event_signature_phase += 0.08 * float(frame_scale)
    canvas_w = max(1, int(effects_canvas.winfo_width()))
    canvas_h = max(1, int(effects_canvas.winfo_height()))
    center_x, center_y, _side_hint = get_effect_origin()

    if crit_active:
        crit_corner_palette = _dimension_vfx_palette(
            "event_crit_corner",
            ["#7f1d1d", "#ef4444"],
        )
        corner_items = event_signature_items.get("crit_corners")
        if not corner_items:
            arc_cfg = {"style": tk.ARC, "width": 3, "outline": crit_corner_palette[-1]}
            corner_items = [
                effects_canvas.create_arc(0, 0, 80, 80, start=90, extent=75, **arc_cfg),
                effects_canvas.create_arc(canvas_w - 80, 0, canvas_w, 80, start=15, extent=75, **arc_cfg),
                effects_canvas.create_arc(0, canvas_h - 80, 80, canvas_h, start=195, extent=75, **arc_cfg),
                effects_canvas.create_arc(canvas_w - 80, canvas_h - 80, canvas_w, canvas_h, start=285, extent=75, **arc_cfg),
            ]
            event_signature_items["crit_corners"] = corner_items
        pulse = 0.35 + (0.65 * abs(math.sin(event_signature_phase * 2.3)))
        corner_color = _blend_color(crit_corner_palette[0], crit_corner_palette[1], pulse)
        arc_size = 64 + (18 * pulse)
        coords = [
            (6, 6, 6 + arc_size, 6 + arc_size),
            (canvas_w - 6 - arc_size, 6, canvas_w - 6, 6 + arc_size),
            (6, canvas_h - 6 - arc_size, 6 + arc_size, canvas_h - 6),
            (canvas_w - 6 - arc_size, canvas_h - 6 - arc_size, canvas_w - 6, canvas_h - 6),
        ]
        for item_id, item_coords in zip(corner_items, coords):
            try:
                effects_canvas.coords(item_id, *item_coords)
                effects_canvas.itemconfig(item_id, outline=corner_color, width=max(2, int(round(2 + pulse * 2))))
                _set_canvas_item_visible(item_id, True)
            except Exception:
                pass
    else:
        for item_id in event_signature_items.get("crit_corners", []):
            _set_canvas_item_visible(item_id, False)

    if festival_active:
        festival_shadow_palette = _dimension_vfx_palette(
            "event_festival_shadow",
            ["#7c2d12", "#9a3412"],
        )
        festival_text_palette = _dimension_vfx_palette(
            "event_festival_text",
            ["#fde68a", "#facc15"],
        )
        banner_items = event_signature_items.get("festival_banner")
        if not banner_items:
            banner_shadow = effects_canvas.create_text(
                canvas_w / 2 + 1,
                18,
                text="FESTIVAL!",
                fill=festival_shadow_palette[0],
                font=("Segoe UI", 12, "bold"),
            )
            banner = effects_canvas.create_text(
                canvas_w / 2,
                17,
                text="FESTIVAL!",
                fill=festival_text_palette[0],
                font=("Segoe UI", 12, "bold"),
            )
            banner_items = [banner_shadow, banner]
            event_signature_items["festival_banner"] = banner_items
        banner_pulse = 0.5 + (0.5 * abs(math.sin(event_signature_phase * 1.7)))
        y = 17 + (1.8 * math.sin(event_signature_phase * 1.3))
        shadow_color = _blend_color(festival_shadow_palette[0], festival_shadow_palette[1], banner_pulse)
        fill_color = _blend_color(festival_text_palette[0], festival_text_palette[1], banner_pulse)
        try:
            effects_canvas.coords(banner_items[0], canvas_w / 2 + 1, y + 1)
            effects_canvas.coords(banner_items[1], canvas_w / 2, y)
            effects_canvas.itemconfig(banner_items[0], fill=shadow_color)
            effects_canvas.itemconfig(banner_items[1], fill=fill_color)
            _set_canvas_item_visible(banner_items[0], True)
            _set_canvas_item_visible(banner_items[1], True)
        except Exception:
            pass
        festival_confetti_spawn_budget += 0.42 * frame_scale
        quality = get_dynamic_vfx_quality()
        spawn_scale = 1.25 if quality >= 0.8 else 0.9
        while festival_confetti_spawn_budget >= 1.0:
            _spawn_festival_confetti(count=max(1, int(round(spawn_scale))))
            festival_confetti_spawn_budget -= 1.0
    else:
        festival_confetti_spawn_budget = 0.0
        for item_id in event_signature_items.get("festival_banner", []):
            _set_canvas_item_visible(item_id, False)

    if bad_luck_active:
        bad_luck_strip_palette = _dimension_vfx_palette(
            "event_bad_luck_strip",
            ["#0f172a", "#1f2937"],
        )
        bad_luck_heart_palette = _dimension_vfx_palette(
            "event_bad_luck_heart",
            ["#fda4af", "#fb7185"],
        )
        bad_luck_shadow_palette = _dimension_vfx_palette(
            "event_bad_luck_heart_shadow",
            ["#7f1d1d", "#9f1239"],
        )
        bad_luck_items = event_signature_items.get("bad_luck")
        if not bad_luck_items:
            top_rect = effects_canvas.create_rectangle(
                0,
                0,
                canvas_w,
                34,
                fill=bad_luck_strip_palette[-1],
                outline="",
                stipple="gray50",
            )
            bottom_rect = effects_canvas.create_rectangle(
                0,
                canvas_h - 34,
                canvas_w,
                canvas_h,
                fill=bad_luck_strip_palette[-1],
                outline="",
                stipple="gray50",
            )
            heart_shadow = effects_canvas.create_text(
                center_x + 1,
                center_y - 64,
                text="💔",
                fill=bad_luck_shadow_palette[0],
                font=("Segoe UI Emoji", 20, "bold"),
            )
            heart = effects_canvas.create_text(
                center_x,
                center_y - 65,
                text="💔",
                fill=bad_luck_heart_palette[0],
                font=("Segoe UI Emoji", 20, "bold"),
            )
            bad_luck_items = [top_rect, bottom_rect, heart_shadow, heart]
            event_signature_items["bad_luck"] = bad_luck_items
        flicker = 0.28 + (0.72 * abs(math.sin(event_signature_phase * 3.2)))
        top_color = _blend_color(bad_luck_strip_palette[0], bad_luck_strip_palette[1], flicker)
        heart_color = _blend_color(bad_luck_heart_palette[0], bad_luck_heart_palette[1], flicker)
        heart_y = center_y - 65 + (1.8 * math.sin(event_signature_phase * 2.4))
        try:
            effects_canvas.coords(bad_luck_items[0], 0, 0, canvas_w, 34)
            effects_canvas.coords(bad_luck_items[1], 0, canvas_h - 34, canvas_w, canvas_h)
            effects_canvas.itemconfig(bad_luck_items[0], fill=top_color)
            effects_canvas.itemconfig(bad_luck_items[1], fill=top_color)
            effects_canvas.coords(bad_luck_items[2], center_x + 1, heart_y + 1)
            effects_canvas.coords(bad_luck_items[3], center_x, heart_y)
            effects_canvas.itemconfig(bad_luck_items[3], fill=heart_color)
            _set_canvas_item_visible(bad_luck_items[0], True)
            _set_canvas_item_visible(bad_luck_items[1], True)
            _set_canvas_item_visible(bad_luck_items[2], True)
            _set_canvas_item_visible(bad_luck_items[3], True)
        except Exception:
            pass
    else:
        for item_id in event_signature_items.get("bad_luck", []):
            _set_canvas_item_visible(item_id, False)

    if blessing_active:
        blessing_outer_palette = _dimension_vfx_palette(
            "event_blessing_outer",
            ["#b45309", "#facc15"],
        )
        blessing_inner_palette = _dimension_vfx_palette(
            "event_blessing_inner",
            ["#fef3c7", "#fde68a"],
        )
        blessing_items = event_signature_items.get("blessing_aura")
        if not blessing_items:
            outer = effects_canvas.create_oval(0, 0, 0, 0, outline=blessing_outer_palette[1], width=3)
            inner = effects_canvas.create_oval(0, 0, 0, 0, outline=blessing_inner_palette[1], width=2)
            blessing_items = [outer, inner]
            event_signature_items["blessing_aura"] = blessing_items
        aura_pulse = 0.35 + (0.65 * abs(math.sin(event_signature_phase * 1.8)))
        outer_r = 58 + (8.5 * aura_pulse)
        inner_r = 41 + (6.0 * aura_pulse)
        outer_color = _blend_color(blessing_outer_palette[0], blessing_outer_palette[1], aura_pulse)
        inner_color = _blend_color(blessing_inner_palette[0], blessing_inner_palette[1], aura_pulse)
        try:
            effects_canvas.coords(
                blessing_items[0],
                center_x - outer_r,
                center_y - outer_r,
                center_x + outer_r,
                center_y + outer_r,
            )
            effects_canvas.coords(
                blessing_items[1],
                center_x - inner_r,
                center_y - inner_r,
                center_x + inner_r,
                center_y + inner_r,
            )
            effects_canvas.itemconfig(blessing_items[0], outline=outer_color, width=max(2, int(round(2 + aura_pulse * 2))))
            effects_canvas.itemconfig(blessing_items[1], outline=inner_color, width=max(1, int(round(1 + aura_pulse * 2))))
            _set_canvas_item_visible(blessing_items[0], True)
            _set_canvas_item_visible(blessing_items[1], True)
        except Exception:
            pass
    else:
        for item_id in event_signature_items.get("blessing_aura", []):
            _set_canvas_item_visible(item_id, False)


def start_vfx_tick():
    global vfx_tick_job, vfx_last_frame_time
    if vfx_tick_job is None:
        vfx_last_frame_time = time.time()
        vfx_tick_job = root.after(20, run_vfx_tick)

def run_vfx_tick():
    global vfx_tick_job, effects_particles, floating_text_effects, vfx_last_frame_time
    if effects_canvas is None or not effects_canvas.winfo_exists():
        vfx_tick_job = None
        vfx_last_frame_time = None
        return

    now = time.time()
    if vfx_last_frame_time is None:
        frame_scale = 1.0
    else:
        dt = max(0.001, now - vfx_last_frame_time)
        frame_scale = max(0.6, min(1.9, dt / (1.0 / 30.0)))
    vfx_last_frame_time = now

    active_particles = []
    for particle in effects_particles:
        delay_left = float(particle.get("delay", 0.0))
        if delay_left > 0.0:
            particle["delay"] = max(0.0, delay_left - frame_scale)
            if not particle.get("_hidden"):
                try:
                    effects_canvas.itemconfig(particle["id"], state=tk.HIDDEN)
                except Exception:
                    pass
                particle["_hidden"] = True
            active_particles.append(particle)
            continue
        elif particle.get("_hidden"):
            try:
                effects_canvas.itemconfig(particle["id"], state=tk.NORMAL)
            except Exception:
                pass
            particle["_hidden"] = False

        particle["life"] -= frame_scale
        drag = particle.get("drag", 1.0)
        particle["vx"] = particle.get("vx", 0.0) * (drag ** frame_scale)
        particle["vy"] = particle.get("vy", 0.0) * (drag ** frame_scale)
        particle["x"] += particle["vx"] * frame_scale
        particle["y"] += particle["vy"] * frame_scale
        particle["vy"] = particle["vy"] + (particle.get("gravity", 0.0) * frame_scale)

        if particle["kind"] == "spark":
            particle["size"] *= particle.get("shrink", 0.91) ** frame_scale
            length = particle.get("length", 7.0)
            tip_x = particle["x"] + (particle["vx"] * length)
            tip_y = particle["y"] + (particle["vy"] * length)
            effects_canvas.coords(
                particle["id"],
                particle["x"],
                particle["y"],
                tip_x,
                tip_y,
            )
            effects_canvas.itemconfig(particle["id"], width=max(1.0, particle["size"]))
        elif particle["kind"] == "burst":
            particle["size"] *= particle.get("shrink", 0.94) ** frame_scale
            radius = max(0.4, particle["size"])
            effects_canvas.coords(
                particle["id"],
                particle["x"] - radius,
                particle["y"] - radius,
                particle["x"] + radius,
                particle["y"] + radius,
            )
        elif particle["kind"] == "ring":
            particle["size"] += particle.get("grow", 1.8) * frame_scale
            particle["grow"] *= particle.get("grow_decay", 0.985) ** frame_scale
            particle["width"] = max(
                0.6,
                particle.get("width", 2.8) * (particle.get("shrink", 0.93) ** frame_scale),
            )
            radius = max(1.0, particle["size"])
            effects_canvas.coords(
                particle["id"],
                particle["x"] - radius,
                particle["y"] - radius,
                particle["x"] + radius,
                particle["y"] + radius,
            )
            effects_canvas.itemconfig(particle["id"], width=particle["width"])
        elif particle["kind"] == "confetti":
            particle["size"] *= particle.get("shrink", 0.995) ** frame_scale
            particle["spin_phase"] = particle.get("spin_phase", 0.0) + (particle.get("spin_speed", 0.2) * frame_scale)
            spin = math.sin(particle["spin_phase"]) * particle.get("tilt", 1.0)
            half_w = max(0.5, particle["size"] * (0.9 + (0.45 * abs(spin))))
            half_h = max(0.4, float(particle.get("height", particle["size"] * 0.7)))
            effects_canvas.coords(
                particle["id"],
                particle["x"] - half_w,
                particle["y"] - half_h,
                particle["x"] + half_w,
                particle["y"] + half_h,
            )
        else:
            if particle.get("shrink") is not None:
                particle["size"] *= particle.get("shrink", 1.0) ** frame_scale
            radius = particle["size"]
            effects_canvas.coords(
                particle["id"],
                particle["x"] - radius,
                particle["y"] - radius,
                particle["x"] + radius,
                particle["y"] + radius,
            )

        if particle.get("colors"):
            max_life = max(1.0, float(particle.get("max_life", particle["life"] + 1)))
            fade_ratio = _clamp01(1.0 - (particle["life"] / max_life))
            color = _gradient_color(particle["colors"], fade_ratio)
            try:
                if particle["kind"] == "spark":
                    effects_canvas.itemconfig(particle["id"], fill=color)
                elif particle["kind"] == "ring":
                    effects_canvas.itemconfig(particle["id"], outline=color)
                else:
                    effects_canvas.itemconfig(particle["id"], fill=color, outline=color)
            except Exception:
                pass

        if particle["kind"] == "ring":
            alive = particle["life"] > 0 and particle.get("width", 0.0) > 0.6
        else:
            if particle["kind"] == "spark":
                size_threshold = 0.65
            elif particle["kind"] == "confetti":
                size_threshold = 0.55
            else:
                size_threshold = 0.35
            alive = particle["life"] > 0 and particle["size"] > size_threshold
        if alive:
            active_particles.append(particle)
        else:
            _delete_canvas_item(particle.get("id"))
    effects_particles = deque(active_particles)

    active_texts = []
    for floating in floating_text_effects:
        floating["life"] -= frame_scale
        floating["age"] = floating.get("age", 0.0) + frame_scale
        floating["phase"] = floating.get("phase", 0.0) + (floating.get("phase_speed", 0.2) * frame_scale)
        sway = math.sin(floating["phase"]) * floating.get("sway", 0.0)
        floating["x"] += (floating["vx"] * frame_scale)
        floating["y"] += floating["vy"] * frame_scale
        floating["vy"] *= 0.98 ** frame_scale
        life_ratio = 1.0 - (floating["life"] / max(1.0, float(floating["max_life"])))
        arc = math.sin(life_ratio * math.pi * float(floating.get("arc_freq", 1.0))) * float(floating.get("arc_amp", 0.0))
        arc = arc * float(floating.get("side_sign", 1))
        draw_x = floating["x"] + arc + sway
        draw_y = floating["y"] - (2.2 * life_ratio * life_ratio)
        text_x = int(round(draw_x))
        text_y = int(round(draw_y))

        scale_in_frames = max(1.0, float(floating.get("scale_in_frames", 6.0)))
        spawn_scale = _clamp01(float(floating.get("spawn_scale", 0.82)))
        scale_t = _clamp01(floating["age"] / scale_in_frames)
        font_scale = spawn_scale + ((1.0 - spawn_scale) * scale_t)
        target_font_size = int(max(10, floating.get("target_font_size", 18)))
        dynamic_font_size = max(10, int(round(target_font_size * font_scale)))
        if floating.get("font_size_current") != dynamic_font_size:
            try:
                effects_canvas.itemconfig(floating["id"], font=("Segoe UI", dynamic_font_size, "bold"))
            except Exception:
                pass
            floating["font_size_current"] = dynamic_font_size

        if floating.get("shadow_id") is not None:
            shadow_x = int(round(draw_x + floating.get("shadow_dx", 1.6)))
            shadow_y = int(round(draw_y + floating.get("shadow_dy", 1.6)))
            effects_canvas.coords(
                floating["shadow_id"],
                shadow_x,
                shadow_y,
            )
            try:
                effects_canvas.itemconfig(floating["shadow_id"], font=("Segoe UI", dynamic_font_size, "bold"))
            except Exception:
                pass
        effects_canvas.coords(floating["id"], text_x, text_y)
        if floating.get("badge_id") is not None:
            badge_x = int(round(draw_x + floating.get("badge_dx", 0.0)))
            badge_y = int(round(draw_y + floating.get("badge_dy", 0.0)))
            effects_canvas.coords(floating["badge_id"], badge_x, badge_y)
            badge_target_font = int(max(10, floating.get("badge_target_font_size", 12)))
            badge_dynamic_font = max(10, int(round(badge_target_font * (spawn_scale + ((1.0 - spawn_scale) * scale_t)))))
            if floating.get("badge_font_size_current") != badge_dynamic_font:
                try:
                    effects_canvas.itemconfig(floating["badge_id"], font=("Segoe UI", badge_dynamic_font, "bold"))
                    if floating.get("badge_shadow_id") is not None:
                        effects_canvas.itemconfig(
                            floating["badge_shadow_id"],
                            font=("Segoe UI", badge_dynamic_font, "bold"),
                        )
                except Exception:
                    pass
                floating["badge_font_size_current"] = badge_dynamic_font
            if floating.get("badge_shadow_id") is not None:
                effects_canvas.coords(
                    floating["badge_shadow_id"],
                    int(round(badge_x + floating.get("badge_shadow_dx", 1.2))),
                    int(round(badge_y + floating.get("badge_shadow_dy", 1.2))),
                )

        # Ease color progression so it doesn't look like rapid flashing.
        fade_ratio = life_ratio
        fade_ratio = fade_ratio * fade_ratio
        effects_canvas.itemconfig(floating["id"], fill=_gradient_color(floating["colors"], fade_ratio))
        if floating.get("shadow_id") is not None and floating.get("shadow_colors"):
            effects_canvas.itemconfig(
                floating["shadow_id"],
                fill=_gradient_color(floating["shadow_colors"], fade_ratio),
            )
        if floating.get("badge_id") is not None and floating.get("badge_colors"):
            effects_canvas.itemconfig(
                floating["badge_id"],
                fill=_gradient_color(floating["badge_colors"], fade_ratio),
            )
        if floating.get("badge_shadow_id") is not None and floating.get("badge_shadow_colors"):
            effects_canvas.itemconfig(
                floating["badge_shadow_id"],
                fill=_gradient_color(floating["badge_shadow_colors"], fade_ratio),
            )

        if floating["life"] > 0:
            active_texts.append(floating)
        else:
            _delete_canvas_item(floating.get("id"))
            _delete_canvas_item(floating.get("shadow_id"))
            _delete_canvas_item(floating.get("badge_id"))
            _delete_canvas_item(floating.get("badge_shadow_id"))
    floating_text_effects = deque(active_texts)
    _update_event_signature_vfx(frame_scale)
    trim_vfx_buffers()
    _track_runtime_queue_watermarks()
    hide_effects_canvas_if_idle()
    vfx_tick_job = root.after(20, run_vfx_tick)

def spawn_click_burst(is_crit=False, origin=None):
    if effects_canvas is None or not effects_canvas.winfo_exists() or not effects_enabled:
        return
    ensure_effects_canvas_visible()

    if origin is None:
        center_x, center_y, _side_hint = get_effect_origin()
    else:
        center_x, center_y = float(origin[0]), float(origin[1])

    if is_crit:
        base_palettes = _dimension_vfx_palette(
            "click_crit_burst",
            [
                ["#fff7b0", "#fde047", "#f59e0b", "#c2410c"],
                ["#fef08a", "#facc15", "#f97316", "#9a3412"],
            ],
        )
        burst_count = 34
        speed_min, speed_max = 3.8, 7.2
        size_min, size_max = 2.2, 5.4
        shrink = 0.90
        gravity = 0.028
        life_min, life_max = 20, 34
    else:
        crumb_palettes = _dimension_vfx_palette(
            "click_crumb_burst",
            [
                ["#ffe8c9", "#f1c27d", "#d99a5e", "#a36538"],
                ["#f8deb3", "#e8b677", "#c9894f", "#88532f"],
                ["#f2d3a1", "#dda565", "#bb7a43", "#744325"],
            ],
        )
        chip_palettes = _dimension_vfx_palette(
            "click_chip_burst",
            [
                ["#9c6a40", "#6d4122", "#4a2b14", "#2f1a0e"],
                ["#8f5b33", "#62381e", "#442613", "#28160b"],
            ],
        )
        burst_count = 26
        speed_min, speed_max = 2.0, 4.6
        size_min, size_max = 1.9, 4.2
        shrink = 0.94
        gravity = 0.05
        life_min, life_max = 20, 34

    quality = get_dynamic_vfx_quality()
    burst_count = max(8 if is_crit else 6, int(round(burst_count * quality)))
    life_min = max(8, int(round(life_min * (0.78 + (quality * 0.22)))))
    life_max = max(life_min + 2, int(round(life_max * (0.78 + (quality * 0.22)))))

    for _ in range(burst_count):
        angle = random.uniform(0.0, 6.28318)
        speed = random.uniform(speed_min, speed_max)
        vx = speed * math.cos(angle)
        vy = speed * math.sin(angle)
        size = random.uniform(size_min, size_max)
        spawn_radius = random.uniform(0.0, 3.6)
        start_x = center_x + (math.cos(angle) * spawn_radius)
        start_y = center_y + (math.sin(angle) * spawn_radius)
        if is_crit:
            colors = random.choice(base_palettes)
            color = colors[0]
            color_steps = colors
            kind = "burst"
            drag = 0.985
        else:
            if random.random() < 0.34:
                colors = random.choice(chip_palettes)
                color = colors[0]
                color_steps = colors
                size = random.uniform(1.2, 2.6)
                kind = "crumb"
                drag = 0.97
            else:
                colors = random.choice(crumb_palettes)
                color = colors[0]
                color_steps = colors
                kind = "crumb"
                drag = 0.982
        item_id = effects_canvas.create_oval(
            start_x - size, start_y - size, start_x + size, start_y + size, fill=color, outline=color
        )
        life = random.randint(life_min, life_max)
        effects_particles.append(
            {
                "kind": kind,
                "id": item_id,
                "x": start_x,
                "y": start_y,
                "vx": vx,
                "vy": vy,
                "drag": drag,
                "gravity": gravity,
                "size": size,
                "shrink": shrink,
                "life": life,
                "max_life": life,
                "colors": color_steps,
            }
        )

    ring_colors = (
        _dimension_vfx_palette(
            "click_crit_ring",
            ["#fff7b0", "#fde047", "#f59e0b", "#f97316", "#b45309", "#7c2d12"],
        )
        if is_crit
        else _dimension_vfx_palette(
            "click_normal_ring",
            ["#fdf6e3", "#f6d8ad", "#e8b87a", "#cf945a", "#9b6135", "#6a3f22"],
        )
    )
    ring_layers = (
        [
            {"size": 8.0, "grow": 5.3, "width": 3.3, "life": 22, "delay": 0.0},
            {"size": 12.0, "grow": 4.5, "width": 2.6, "life": 20, "delay": 1.8},
            {"size": 18.0, "grow": 3.8, "width": 2.1, "life": 18, "delay": 3.5},
        ]
        if is_crit
        else [
            {"size": 10.0, "grow": 3.4, "width": 2.1, "life": 18, "delay": 0.0},
            {"size": 14.0, "grow": 2.8, "width": 1.7, "life": 16, "delay": 2.0},
        ]
    )
    for layer in ring_layers:
        ring_id = effects_canvas.create_oval(
            center_x - layer["size"],
            center_y - layer["size"],
            center_x + layer["size"],
            center_y + layer["size"],
            outline=ring_colors[0],
            width=layer["width"],
        )
        effects_particles.append(
            {
                "kind": "ring",
                "id": ring_id,
                "x": center_x,
                "y": center_y,
                "vx": 0.0,
                "vy": 0.0,
                "drag": 1.0,
                "gravity": 0.0,
                "size": float(layer["size"]),
                "grow": float(layer["grow"]),
                "grow_decay": 0.978 if is_crit else 0.982,
                "width": float(layer["width"]),
                "shrink": 0.90 if is_crit else 0.915,
                "life": int(layer["life"]),
                "max_life": int(layer["life"]),
                "colors": ring_colors,
                "delay": float(layer.get("delay", 0.0)),
            }
        )

    if is_crit:
        # Crit-only sparks to make critical clicks obvious instantly.
        for _ in range(14):
            angle = random.uniform(0.0, 6.28318)
            speed = random.uniform(5.0, 9.0)
            vx = speed * math.cos(angle)
            vy = speed * math.sin(angle)
            width = random.uniform(1.6, 2.9)
            spark_colors = _dimension_vfx_palette(
                "click_crit_sparks",
                ["#fff7b0", "#fde047", "#f59e0b", "#b45309"],
            )
            spark_id = effects_canvas.create_line(
                center_x,
                center_y,
                center_x,
                center_y,
                fill=spark_colors[0],
                width=width,
                capstyle=tk.ROUND,
            )
            life = random.randint(10, 18)
            effects_particles.append(
                {
                    "kind": "spark",
                    "id": spark_id,
                    "x": center_x,
                    "y": center_y,
                    "vx": vx,
                    "vy": vy,
                    "drag": 0.9,
                    "gravity": 0.0,
                    "size": width,
                    "length": random.uniform(2.8, 4.6),
                    "shrink": 0.87,
                    "life": life,
                    "max_life": life,
                    "colors": spark_colors,
                }
            )

    trim_vfx_buffers()

def spawn_floating_cookie_text(cookie_gain, is_crit=False, origin=None, side_hint=None):
    global floating_text_layout_state
    if effects_canvas is None or not effects_canvas.winfo_exists() or not effects_enabled:
        return
    ensure_effects_canvas_visible()
    quality = get_dynamic_vfx_quality()
    if quality < 0.5 and len(floating_text_effects) >= int(MAX_FLOATING_TEXTS * 0.8):
        return

    value_text, crit_badge_text = format_click_feedback_text(cookie_gain, bool(is_crit))
    canvas_width = effects_canvas.winfo_width()
    canvas_height = effects_canvas.winfo_height()
    center_canvas_x = canvas_width / 2
    center_canvas_y = canvas_height / 2
    if button is not None and button.winfo_exists():
        try:
            center_canvas_x = (
                button.winfo_rootx()
                + (button.winfo_width() / 2)
                - effects_canvas.winfo_rootx()
            )
            center_canvas_y = (
                button.winfo_rooty()
                + (button.winfo_height() / 2)
                - effects_canvas.winfo_rooty()
            )
        except Exception:
            pass

    button_half_width = (button.winfo_width() / 2) if button is not None and button.winfo_exists() else 50.0
    button_half_height = (button.winfo_height() / 2) if button is not None and button.winfo_exists() else 50.0
    layout = compute_floating_text_layout(
        is_crit=bool(is_crit),
        side_hint=side_hint,
        origin=origin,
        canvas_width=float(canvas_width),
        canvas_height=float(canvas_height),
        center_x=float(center_canvas_x),
        center_y=float(center_canvas_y),
        button_half_width=float(button_half_width),
        button_half_height=float(button_half_height),
        text_length=len(value_text),
        state=floating_text_layout_state,
    )
    floating_text_layout_state.update(dict(layout.get("state_updates", {})))

    center_x = float(layout["x"])
    center_y = float(layout["y"])
    side_sign = int(layout.get("side_sign", 1))
    anchor_token = str(layout.get("anchor", "w")).lower()
    if anchor_token.startswith("e"):
        text_anchor = tk.E
    elif anchor_token.startswith("w"):
        text_anchor = tk.W
    elif anchor_token.startswith("n"):
        text_anchor = tk.N
    elif anchor_token.startswith("s"):
        text_anchor = tk.S
    else:
        text_anchor = tk.CENTER
    font_size = int(layout.get("font_size", 19))
    if is_crit:
        colors = list(
            _dimension_vfx_palette(
                "floating_crit_text",
                layout.get("primary_colors", ["#fffce8", "#fde68a", "#fbbf24", "#f59e0b", "#ef4444"]),
            )
        )
        shadow_colors = list(
            _dimension_vfx_palette(
                "floating_crit_shadow",
                layout.get("shadow_colors", ["#1f2937", "#111827", "#020617", "#111827", "#020617"]),
            )
        )
    else:
        colors = list(
            _dimension_vfx_palette(
                "floating_normal_text",
                layout.get("primary_colors", ["#fff7ed", "#fed7aa", "#fdba74", "#fb923c", "#f97316"]),
            )
        )
        shadow_colors = list(
            _dimension_vfx_palette(
                "floating_normal_shadow",
                layout.get("shadow_colors", ["#7c2d12", "#7c2d12", "#431407", "#1c1917", "#0f172a"]),
            )
        )
    shadow_dx = 2.0
    shadow_dy = 2.0

    shadow_id = effects_canvas.create_text(
        center_x + shadow_dx,
        center_y + shadow_dy,
        text=value_text,
        fill=shadow_colors[0],
        font=("Segoe UI", font_size, "bold"),
        anchor=text_anchor,
    )
    item_id = effects_canvas.create_text(
        center_x,
        center_y,
        text=value_text,
        fill=colors[0],
        font=("Segoe UI", font_size, "bold"),
        anchor=text_anchor,
    )

    badge_id = None
    badge_shadow_id = None
    badge_dx = 0.0
    badge_dy = 0.0
    badge_shadow_dx = 1.2
    badge_shadow_dy = 1.2
    badge_colors = list(
        _dimension_vfx_palette(
            "floating_badge",
            ["#fff1a6", "#fde68a", "#f59e0b", "#ef4444"],
        )
    )
    badge_shadow_colors = list(
        _dimension_vfx_palette(
            "floating_badge_shadow",
            ["#7c2d12", "#9a3412", "#b45309", "#7c2d12"],
        )
    )
    badge_font_size = max(12, font_size - 6)

    if crit_badge_text:
        badge_gap = max(15.0, font_size * 0.82)
        if text_anchor == tk.W:
            badge_dx = -badge_gap
            badge_dy = -max(3.0, font_size * 0.14)
            badge_anchor = tk.E
        elif text_anchor == tk.E:
            badge_dx = badge_gap
            badge_dy = -max(3.0, font_size * 0.14)
            badge_anchor = tk.W
        else:
            badge_dx = 0.0
            badge_dy = -badge_gap
            badge_anchor = tk.S
        badge_shadow_id = effects_canvas.create_text(
            center_x + badge_dx + badge_shadow_dx,
            center_y + badge_dy + badge_shadow_dy,
            text=crit_badge_text,
            fill=badge_shadow_colors[0],
            font=("Segoe UI", badge_font_size, "bold"),
            anchor=badge_anchor,
        )
        badge_id = effects_canvas.create_text(
            center_x + badge_dx,
            center_y + badge_dy,
            text=crit_badge_text,
            fill=badge_colors[0],
            font=("Segoe UI", badge_font_size, "bold"),
            anchor=badge_anchor,
        )

    if shadow_id is not None:
        effects_canvas.tag_raise(shadow_id)
    effects_canvas.tag_raise(item_id)
    if badge_shadow_id is not None:
        effects_canvas.tag_raise(badge_shadow_id)
    if badge_id is not None:
        effects_canvas.tag_raise(badge_id)

    dx, dy = clamp_canvas_item_inside(item_id, padding=18)
    if dx or dy:
        effects_canvas.move(shadow_id, dx, dy)
        center_x += dx
        center_y += dy
        if badge_shadow_id is not None:
            effects_canvas.move(badge_shadow_id, dx, dy)
        if badge_id is not None:
            effects_canvas.move(badge_id, dx, dy)

    base_life = int(layout.get("life", 40))
    life = max(16, int(round(base_life * (0.72 + (0.28 * quality)))))
    floating_text_effects.append(
        {
            "id": item_id,
            "shadow_id": shadow_id,
            "shadow_dx": shadow_dx,
            "shadow_dy": shadow_dy,
            "badge_id": badge_id,
            "badge_shadow_id": badge_shadow_id,
            "badge_dx": badge_dx,
            "badge_dy": badge_dy,
            "badge_shadow_dx": badge_shadow_dx,
            "badge_shadow_dy": badge_shadow_dy,
            "x": center_x,
            "y": center_y,
            "side_sign": side_sign,
            "vx": float(layout.get("vx", side_sign * 0.26)),
            "vy": float(layout.get("vy", -1.05)),
            "sway": float(layout.get("sway", 0.055)),
            "phase": float(layout.get("phase", 0.0)),
            "phase_speed": float(layout.get("phase_speed", 0.18)),
            "arc_amp": float(layout.get("arc_amp", 20.0)),
            "arc_freq": float(layout.get("arc_freq", 1.0)),
            "scale_in_frames": float(layout.get("scale_in_frames", 6.0)),
            "spawn_scale": float(layout.get("spawn_scale", 0.82)),
            "target_font_size": int(font_size),
            "badge_target_font_size": int(badge_font_size),
            "age": 0.0,
            "font_size_current": None,
            "badge_font_size_current": None,
            "life": life,
            "max_life": life,
            "colors": colors,
            "shadow_colors": shadow_colors,
            "badge_colors": badge_colors,
            "badge_shadow_colors": badge_shadow_colors,
        }
    )
    if is_crit:
        shock_colors = list(
            _dimension_vfx_palette(
                "floating_crit_shock",
                ["#fff7b0", "#fde047", "#f59e0b", "#ea580c"],
            )
        )
        shock_id = effects_canvas.create_oval(
            center_x - 9,
            center_y - 9,
            center_x + 9,
            center_y + 9,
            outline=shock_colors[min(1, len(shock_colors) - 1)],
            width=2.2,
        )
        shock_life = max(14, int(round(16 * (0.75 + (quality * 0.25)))))
        effects_particles.append(
            {
                "kind": "ring",
                "id": shock_id,
                "x": center_x,
                "y": center_y,
                "vx": 0.0,
                "vy": 0.0,
                "drag": 1.0,
                "gravity": 0.0,
                "size": 9.0,
                "grow": 5.0,
                "grow_decay": 0.976,
                "width": 2.2,
                "shrink": 0.9,
                "life": shock_life,
                "max_life": shock_life,
                "colors": shock_colors,
            }
        )
    trim_vfx_buffers()

def play_cookie_squish(origin=None):
    global cookie_squish_job, cookie_squish_items
    if effects_canvas is None or not effects_canvas.winfo_exists() or not effects_enabled:
        return
    ensure_effects_canvas_visible()
    try:
        if cookie_squish_job is not None:
            root.after_cancel(cookie_squish_job)
    except Exception:
        pass
    for item_id in cookie_squish_items:
        try:
            effects_canvas.delete(item_id)
        except Exception:
            pass
    cookie_squish_items = []

    if origin is None:
        center_x, center_y, _side_hint = get_effect_origin()
    else:
        center_x, center_y = float(origin[0]), float(origin[1])
    shadow_colors = list(
        _dimension_vfx_palette(
            "cookie_squish_shadow",
            ["#b87946", "#9f623a", "#855130", "#6d4228", "#5a3620"],
        )
    )
    halo_colors = list(
        _dimension_vfx_palette(
            "cookie_squish_halo",
            ["#f4d4aa", "#e8bf86", "#d89f67", "#bb804e", "#8e5c34"],
        )
    )

    shadow_id = effects_canvas.create_oval(
        center_x - 24,
        center_y + 18,
        center_x + 24,
        center_y + 26,
        outline=shadow_colors[0],
        width=2
    )
    halo_id = effects_canvas.create_oval(
        center_x - 34,
        center_y - 34,
        center_x + 34,
        center_y + 34,
        outline=halo_colors[0],
        width=2
    )
    cookie_squish_items = [shadow_id, halo_id]

    def cleanup():
        global cookie_squish_job, cookie_squish_items
        cookie_squish_job = None
        for item_id in cookie_squish_items:
            try:
                effects_canvas.delete(item_id)
            except Exception:
                pass
        cookie_squish_items = []

    def animate(step=0):
        global cookie_squish_job
        if effects_canvas is None or not effects_canvas.winfo_exists():
            cleanup()
            return
        if step >= 9:
            cleanup()
            return

        stretch = 1.0 + (step * 0.17)
        shadow_half_w = 24 * stretch
        shadow_top = center_y + 18 + (step * 0.55)
        shadow_bottom = center_y + 26 + (step * 0.9)
        effects_canvas.coords(
            shadow_id,
            center_x - shadow_half_w,
            shadow_top,
            center_x + shadow_half_w,
            shadow_bottom
        )

        halo_radius = 34 + (step * 2.7)
        effects_canvas.coords(
            halo_id,
            center_x - halo_radius,
            center_y - halo_radius,
            center_x + halo_radius,
            center_y + halo_radius
        )

        idx = min(len(shadow_colors) - 1, step // 2)
        halo_idx = min(len(halo_colors) - 1, step // 2)
        effects_canvas.itemconfig(shadow_id, outline=shadow_colors[idx], width=max(1, 3 - (step // 3)))
        effects_canvas.itemconfig(halo_id, outline=halo_colors[halo_idx], width=max(1, 3 - (step // 3)))
        cookie_squish_job = root.after(14, animate, step + 1)

    animate()

def play_crit_flash(origin=None, side_hint=None):
    if effects_canvas is None or not effects_canvas.winfo_exists() or not effects_enabled:
        return
    ensure_effects_canvas_visible()
    canvas_width = effects_canvas.winfo_width()
    canvas_height = effects_canvas.winfo_height()
    if origin is None:
        center_x, center_y, side = get_effect_origin()
    else:
        center_x, center_y = float(origin[0]), float(origin[1])
        side = -1 if (side_hint is not None and side_hint < 0) else 1
    ring_colors = list(
        _dimension_vfx_palette(
            "crit_flash_ring",
            ["#fde047", "#facc15", "#f59e0b", "#ea580c", "#c2410c"],
        )
    )
    text_colors = list(
        _dimension_vfx_palette(
            "crit_flash_text",
            ["#fff7b0", "#fde047", "#f59e0b", "#ea580c"],
        )
    )
    shadow_colors = list(
        _dimension_vfx_palette(
            "crit_flash_shadow",
            ["#7c2d12", "#9a3412", "#b45309", "#c2410c"],
        )
    )

    ring_outer_id = effects_canvas.create_oval(
        center_x - 22,
        center_y - 22,
        center_x + 22,
        center_y + 22,
        outline=ring_colors[0],
        width=3
    )
    ring_inner_id = effects_canvas.create_oval(
        center_x - 10,
        center_y - 10,
        center_x + 10,
        center_y + 10,
        outline=ring_colors[min(1, len(ring_colors) - 1)],
        width=2
    )

    button_half_width = (button.winfo_width() / 2) if button is not None and button.winfo_exists() else 50
    button_half_height = (button.winfo_height() / 2) if button is not None and button.winfo_exists() else 50
    side_sign = side if side_hint is not None else (-1 if random.random() < 0.5 else 1)
    text_x = center_x + (side_sign * (button_half_width + random.uniform(24, 38)))
    text_y = center_y + random.uniform(-6, button_half_height * 0.4)
    text_x = min(canvas_width - 18, max(18, text_x))
    text_y = min(canvas_height - 20, max(canvas_height * 0.34, text_y))
    shadow_text_id = effects_canvas.create_text(
        text_x + 2,
        text_y + 2,
        text="CRIT!",
        fill=shadow_colors[0],
        font=("Segoe UI", 17, "bold")
    )
    text_id = effects_canvas.create_text(
        text_x,
        text_y,
        text="CRIT!",
        fill=text_colors[0],
        font=("Segoe UI", 17, "bold")
    )
    effects_canvas.tag_raise(text_id)
    dx, dy = clamp_canvas_item_inside(text_id, padding=10)
    if dx or dy:
        effects_canvas.move(shadow_text_id, dx, dy)
        text_x += dx
        text_y += dy
    def cleanup():
        for item_id in (ring_outer_id, ring_inner_id, shadow_text_id, text_id):
            try:
                effects_canvas.delete(item_id)
            except Exception:
                pass

    def animate(step=0):
        if effects_canvas is None or not effects_canvas.winfo_exists():
            return
        if step >= 12:
            cleanup()
            return

        outer_radius = 22 + (step * 10)
        inner_radius = 10 + (step * 6.5)
        effects_canvas.coords(
            ring_outer_id,
            center_x - outer_radius,
            center_y - outer_radius,
            center_x + outer_radius,
            center_y + outer_radius
        )
        effects_canvas.coords(
            ring_inner_id,
            center_x - inner_radius,
            center_y - inner_radius,
            center_x + inner_radius,
            center_y + inner_radius
        )

        color_idx = min(len(ring_colors) - 1, step // 2)
        effects_canvas.itemconfig(ring_outer_id, outline=ring_colors[color_idx], width=max(1, 4 - (step // 3)))
        effects_canvas.itemconfig(ring_inner_id, outline=ring_colors[min(len(ring_colors) - 1, color_idx + 1)], width=max(1, 3 - (step // 4)))

        drift_y = step * 1.1
        drift_x = -side_sign * (step * 0.35)
        effects_canvas.coords(text_id, text_x + drift_x, text_y - drift_y)
        effects_canvas.coords(shadow_text_id, text_x + drift_x + 2, text_y - drift_y + 2)
        text_idx = min(len(text_colors) - 1, step // 3)
        effects_canvas.itemconfig(text_id, fill=text_colors[text_idx])
        effects_canvas.itemconfig(shadow_text_id, fill=shadow_colors[text_idx])
        root.after(24, animate, step + 1)

    animate()

def spawn_ambient_particle():
    if (
        effects_canvas is None
        or not effects_canvas.winfo_exists()
        or not effects_enabled
        or not AMBIENT_EFFECTS_ENABLED
    ):
        return
    if get_dynamic_vfx_quality() < 0.6 and random.random() < 0.75:
        return
    ensure_effects_canvas_visible()
    ambient_count = sum(1 for p in effects_particles if p["kind"] == "ambient")
    if ambient_count >= 14:
        return
    colors = get_theme_particle_colors()
    canvas_width = effects_canvas.winfo_width()
    canvas_height = effects_canvas.winfo_height()
    x = random.uniform(12, max(14, canvas_width - 12))
    y = canvas_height + random.uniform(4, 16)
    size = random.uniform(1.2, 2.8)
    color = random.choice(colors)
    item_id = effects_canvas.create_oval(x - size, y - size, x + size, y + size, fill=color, outline=color)
    life = random.randint(70, 125)
    effects_particles.append(
        {
            "kind": "ambient",
            "id": item_id,
            "x": x,
            "y": y,
            "vx": random.uniform(-0.2, 0.2),
            "vy": random.uniform(-0.85, -0.35),
            "gravity": -0.002,
            "drag": 0.995,
            "size": size,
            "shrink": 0.998,
            "life": life,
            "max_life": life,
            "colors": [
                _blend_color(color, "#ffffff", 0.35),
                color,
                _blend_color(color, "#64748b", 0.3),
                _blend_color(color, "#334155", 0.6),
            ],
        }
    )

def ambient_particles_loop():
    global ambient_spawn_job
    if not AMBIENT_EFFECTS_ENABLED:
        ambient_spawn_job = None
        return
    if effects_canvas is not None and effects_canvas.winfo_exists():
        if random.random() < 0.9:
            spawn_ambient_particle()
    delay = random.randint(340, 560)
    ambient_spawn_job = root.after(delay, ambient_particles_loop)

def start_ambient_particles():
    global ambient_spawn_job
    if not AMBIENT_EFFECTS_ENABLED:
        return
    if ambient_spawn_job is None:
        ambient_spawn_job = root.after(500, ambient_particles_loop)

def _target_xp_progress_ratio():
    if xp_for_next_level <= 0:
        return 0.0
    try:
        return _clamp01(float(current_xp) / float(xp_for_next_level))
    except Exception:
        return 0.0

def _schedule_xp_bar_animation():
    global xp_bar_anim_job
    if xp_bar_anim_job is not None:
        return
    try:
        if root is None or not root.winfo_exists():
            return
    except Exception:
        return
    try:
        xp_bar_anim_job = root.after(XP_BAR_ANIMATION_INTERVAL_MS, _xp_bar_animation_tick)
    except Exception:
        xp_bar_anim_job = None

def _xp_bar_animation_tick():
    global xp_bar_anim_job
    xp_bar_anim_job = None
    try:
        update_xp_bar()
    except Exception:
        xp_bar_anim_job = None

def trigger_xp_pulse(strength=0.35):
    global xp_pulse_strength, xp_pulse_job
    xp_pulse_strength = min(1.0, xp_pulse_strength + _clamp01(strength))
    request_xp_bar_refresh(force=False)
    _schedule_xp_bar_animation()
    if xp_pulse_job is None:
        xp_pulse_job = root.after(40, decay_xp_pulse)

def decay_xp_pulse():
    global xp_pulse_strength, xp_pulse_job
    xp_pulse_strength = max(0.0, xp_pulse_strength - 0.08)
    request_xp_bar_refresh(force=False)
    _schedule_xp_bar_animation()
    if xp_pulse_strength <= 0.0:
        xp_pulse_job = None
        return
    xp_pulse_job = root.after(40, decay_xp_pulse)

def play_shop_purchase_shimmer(target_window, on_done=None):
    """Run a subtle shimmer stripe across a shop window."""
    if target_window is None or not target_window.winfo_exists():
        if on_done is not None:
            on_done()
        return
    try:
        target_window.update_idletasks()
    except Exception:
        pass
    stripe = tk.Frame(target_window, bg="#fffde7")
    stripe.place(x=-90, y=0, width=90, relheight=1)

    def step(position=-90, phase=0):
        if not target_window.winfo_exists():
            return
        width = max(1, target_window.winfo_width())
        if position > width + 10:
            try:
                stripe.destroy()
            except Exception:
                pass
            if on_done is not None:
                on_done()
            return
        stripe.config(bg="#fffde7" if phase % 2 == 0 else "#fff59d")
        stripe.place_configure(x=position)
        target_window.after(14, step, position + 24, phase + 1)

    step()

def apply_background_parallax(offset_x=0, offset_y=0):
    if not hasattr(left_panel, "bg_label") or not left_panel.bg_label.winfo_exists():
        return
    try:
        left_panel.bg_label.place_configure(
            x=-BACKGROUND_PARALLAX_PADDING + int(round(offset_x)),
            y=-BACKGROUND_PARALLAX_PADDING + int(round(offset_y))
        )
        refresh_effects_canvas_backdrop()
        schedule_faux_transparent_refresh()
    except Exception:
        pass

def stop_background_parallax_loop():
    global background_parallax_job
    try:
        if background_parallax_job is not None:
            root.after_cancel(background_parallax_job)
    except Exception:
        pass
    background_parallax_job = None

def start_background_parallax_loop():
    global background_parallax_job
    if background_parallax_job is None:
        background_parallax_job = root.after(16, background_parallax_tick)

def set_background_parallax_target(offset_x=0.0, offset_y=0.0, snap=False):
    global background_parallax_target_x, background_parallax_target_y, background_parallax_current_x, background_parallax_current_y
    max_shift = float(BACKGROUND_PARALLAX_MAX_SHIFT)
    background_parallax_target_x = max(-max_shift, min(max_shift, float(offset_x)))
    background_parallax_target_y = max(-max_shift, min(max_shift, float(offset_y)))
    if snap:
        background_parallax_current_x = background_parallax_target_x
        background_parallax_current_y = background_parallax_target_y
        apply_background_parallax(background_parallax_current_x, background_parallax_current_y)
        return
    start_background_parallax_loop()

def background_parallax_tick():
    global background_parallax_job, background_parallax_current_x, background_parallax_current_y
    if not hasattr(left_panel, "bg_label") or not left_panel.bg_label.winfo_exists():
        background_parallax_job = None
        return

    dx = background_parallax_target_x - background_parallax_current_x
    dy = background_parallax_target_y - background_parallax_current_y
    background_parallax_current_x += dx * BACKGROUND_PARALLAX_SMOOTHING
    background_parallax_current_y += dy * BACKGROUND_PARALLAX_SMOOTHING

    if abs(dx) <= BACKGROUND_PARALLAX_REST_EPSILON:
        background_parallax_current_x = background_parallax_target_x
    if abs(dy) <= BACKGROUND_PARALLAX_REST_EPSILON:
        background_parallax_current_y = background_parallax_target_y

    apply_background_parallax(background_parallax_current_x, background_parallax_current_y)

    still_moving = (
        abs(background_parallax_target_x - background_parallax_current_x) > BACKGROUND_PARALLAX_REST_EPSILON
        or abs(background_parallax_target_y - background_parallax_current_y) > BACKGROUND_PARALLAX_REST_EPSILON
    )
    if still_moving:
        background_parallax_job = root.after(16, background_parallax_tick)
    else:
        background_parallax_job = None

def on_left_panel_motion(event=None):
    if event is None:
        return
    if not hasattr(left_panel, "bg_label") or not left_panel.bg_label.winfo_exists():
        return
    width = max(1, left_panel.winfo_width())
    height = max(1, left_panel.winfo_height())
    try:
        if event.widget is left_panel:
            px, py = event.x, event.y
        else:
            px = event.x_root - left_panel.winfo_rootx()
            py = event.y_root - left_panel.winfo_rooty()
    except Exception:
        return

    if px < 0 or py < 0 or px > width or py > height:
        return

    nx = ((px / width) - 0.5) * 2.0
    ny = ((py / height) - 0.5) * 2.0
    dx = -nx * BACKGROUND_PARALLAX_MAX_SHIFT
    dy = -ny * BACKGROUND_PARALLAX_MAX_SHIFT
    set_background_parallax_target(dx, dy)

def on_left_panel_leave(event=None):
    set_background_parallax_target(0, 0)

def stop_merchant_pulse():
    global merchant_pulse_job
    try:
        if merchant_pulse_job is not None:
            root.after_cancel(merchant_pulse_job)
    except Exception:
        pass
    merchant_pulse_job = None
    if merchant_button is not None and merchant_button.winfo_exists():
        try:
            merchant_button.config(bg="#ffcc80")
        except Exception:
            pass

def merchant_pulse_tick(phase=0):
    global merchant_pulse_job
    if not merchant_active or merchant_button is None or not merchant_button.winfo_exists():
        stop_merchant_pulse()
        return
    pulse_color = "#ffcc80" if phase % 2 == 0 else "#ffb74d"
    try:
        merchant_button.config(bg=pulse_color)
    except Exception:
        pass
    merchant_pulse_job = root.after(360, merchant_pulse_tick, phase + 1)

def play_merchant_entrance():
    if merchant_button is None or not merchant_button.winfo_exists():
        return
    try:
        root.bell()
    except Exception:
        pass

    def step(index=0):
        if merchant_button is None or not merchant_button.winfo_exists():
            return
        top_pad = max(2, 14 - (index * 2))
        try:
            merchant_button.pack_configure(pady=(top_pad, 8))
        except Exception:
            pass
        if index < 6:
            root.after(34, step, index + 1)

    step()
    stop_merchant_pulse()
    merchant_pulse_tick(0)

def iter_upgrade_buttons():
    for btn in building_buy_buttons.values():
        if btn is not None:
            yield btn
    for btn in economy_upgrade_buy_buttons.values():
        if btn is not None:
            yield btn


def _purchase_key(item_type, item_id):
    return f"{str(item_type)}:{str(item_id)}"


def _valid_purchase_keys():
    keys = set()
    for building in economy_engine.config.buildings:
        keys.add(_purchase_key("building", building["id"]))
    for upgrade_id in ("click_power", "crit_chance", "crit_power", "xp_boost"):
        keys.add(_purchase_key("upgrade", upgrade_id))
    return keys


def _normalize_pinned_purchase_keys(raw_keys):
    normalized = []
    valid_keys = _valid_purchase_keys()
    if not isinstance(raw_keys, (list, tuple, set)):
        raw_keys = []
    for key in raw_keys:
        key_str = str(key).strip()
        if key_str in valid_keys and key_str not in normalized:
            normalized.append(key_str)
        if len(normalized) >= MAX_PINNED_PURCHASES:
            break
    return set(normalized)


def _is_purchase_pinned(item_type, item_id):
    return _purchase_key(item_type, item_id) in pinned_purchase_keys


def _refresh_pin_button_visual(item_key):
    pin_btn = economy_pin_buttons.get(item_key)
    if pin_btn is None or not pin_btn.winfo_exists():
        return
    pinned = item_key in pinned_purchase_keys
    label_text = "★" if pinned else "☆"
    tooltip = "Unpin" if pinned else "Pin"
    visual_key = (bool(pinned), label_text, tooltip)
    if getattr(pin_btn, "_pin_visual_key", None) == visual_key:
        return
    try:
        pin_btn.config(
            text=label_text,
            bg="#fde68a" if pinned else "#dbeafe",
            fg="#78350f" if pinned else "#1e3a8a",
            activebackground="#fcd34d" if pinned else "#bfdbfe",
            activeforeground="#78350f" if pinned else "#1e3a8a",
            highlightbackground="#f59e0b" if pinned else "#93c5fd",
        )
    except Exception:
        pass
    try:
        pin_btn._tooltip_text = tooltip
        pin_btn._pin_visual_key = visual_key
    except Exception:
        pass


def refresh_pinned_purchase_layout():
    global economy_pinned_layout_signature
    if upgrades_content_frame is None or not upgrades_content_frame.winfo_exists():
        return

    for item_key in list(economy_pin_buttons.keys()):
        _refresh_pin_button_visual(item_key)

    def _order_with_pins(item_type, ids):
        pinned = [item_id for item_id in ids if _purchase_key(item_type, item_id) in pinned_purchase_keys]
        rest = [item_id for item_id in ids if _purchase_key(item_type, item_id) not in pinned_purchase_keys]
        return pinned + rest

    ordered_building_rows = []
    for b_id in _order_with_pins("building", economy_building_order):
        row = economy_item_frames.get(_purchase_key("building", b_id))
        if row is None or not row.winfo_exists():
            continue
        ordered_building_rows.append((b_id, row))

    ordered_upgrade_rows = []
    for up_id in _order_with_pins("upgrade", economy_upgrade_order):
        row = economy_item_frames.get(_purchase_key("upgrade", up_id))
        if row is None or not row.winfo_exists():
            continue
        ordered_upgrade_rows.append((up_id, row))

    layout_signature = (
        tuple(b_id for b_id, _row in ordered_building_rows),
        tuple(up_id for up_id, _row in ordered_upgrade_rows),
    )
    if layout_signature == economy_pinned_layout_signature:
        return
    economy_pinned_layout_signature = layout_signature

    if upgrades_header_label is not None and upgrades_header_label.winfo_exists():
        for _b_id, row in ordered_building_rows:
            try:
                row.pack_forget()
                row.pack(fill=tk.X, padx=10, pady=6, before=upgrades_header_label)
            except Exception:
                pass

    for _up_id, row in ordered_upgrade_rows:
        try:
            row.pack_forget()
            row.pack(fill=tk.X, padx=10, pady=6)
        except Exception:
            pass


def _set_row_affordability_visual(item_key, affordable):
    row = economy_item_frames.get(item_key)
    if row is None or not row.winfo_exists():
        return
    pinned = item_key in pinned_purchase_keys
    visual_key = (bool(affordable), bool(pinned))
    if getattr(row, "_afford_visual_key", None) == visual_key:
        return
    row._afford_visual_key = visual_key
    base_border = "#eab308" if pinned else UI_BORDER
    target_border = "#84cc16" if affordable else base_border
    target_bg = "#f8fff0" if affordable else ECONOMY_CARD_BG
    try:
        row.config(highlightbackground=target_border, bg=target_bg)
    except Exception:
        pass
    for child in row.winfo_children():
        if isinstance(child, tk.Label):
            try:
                child.config(bg=target_bg)
            except Exception:
                pass


def toggle_purchase_pin(item_type, item_id):
    item_key = _purchase_key(item_type, item_id)
    if item_key in pinned_purchase_keys:
        pinned_purchase_keys.discard(item_key)
        _refresh_pin_button_visual(item_key)
        refresh_pinned_purchase_layout()
        update_display(force_panel_refresh=True)
        schedule_save(400)
        return
    if len(pinned_purchase_keys) >= MAX_PINNED_PURCHASES:
        notify(f"You can pin up to {MAX_PINNED_PURCHASES} purchases.")
        return
    pinned_purchase_keys.add(item_key)
    _refresh_pin_button_visual(item_key)
    refresh_pinned_purchase_layout()
    update_display(force_panel_refresh=True)
    schedule_save(400)


def _normalize_prestige_shop_state():
    if not hasattr(economy_state, "prestige_shop_levels") or not isinstance(economy_state.prestige_shop_levels, dict):
        economy_state.prestige_shop_levels = {}
    if not hasattr(economy_state, "prestige_spent_points"):
        economy_state.prestige_spent_points = 0
    try:
        economy_state.prestige_spent_points = max(0, int(economy_state.prestige_spent_points))
    except Exception:
        economy_state.prestige_spent_points = 0

    for upgrade_id, cfg in PRESTIGE_SHOP_UPGRADES.items():
        raw_level = economy_state.prestige_shop_levels.get(upgrade_id, 0)
        try:
            normalized_level = int(raw_level)
        except Exception:
            normalized_level = 0
        max_level = max(0, int(cfg.get("max_level", 0)))
        economy_state.prestige_shop_levels[upgrade_id] = max(0, min(max_level, normalized_level))

    total_points = max(0, int(getattr(economy_state, "prestige_points", 0)))
    economy_state.prestige_spent_points = min(total_points, int(economy_state.prestige_spent_points))


def get_prestige_shop_level(upgrade_id):
    _normalize_prestige_shop_state()
    return int(economy_state.prestige_shop_levels.get(upgrade_id, 0))


def prestige_shop_upgrade_cost(upgrade_id, level=None):
    cfg = PRESTIGE_SHOP_UPGRADES.get(str(upgrade_id))
    if not cfg:
        return 999999
    current_level = get_prestige_shop_level(upgrade_id) if level is None else max(0, int(level))
    base_cost = max(1, int(cfg.get("base_cost", 1)))
    step_cost = max(0, int(cfg.get("cost_step", 1)))
    step_every = max(1, int(cfg.get("cost_step_every", 5)))
    return base_cost + ((current_level // step_every) * step_cost)


def get_prestige_points_available():
    _normalize_prestige_shop_state()
    total_points = max(0, int(economy_state.prestige_points))
    spent_points = max(0, int(economy_state.prestige_spent_points))
    return max(0, total_points - spent_points)


def _normalize_chrono_shop_state():
    global chrono_shards, chrono_shop_levels
    try:
        chrono_shards = max(0, int(chrono_shards))
    except Exception:
        chrono_shards = 0
    if not isinstance(chrono_shop_levels, dict):
        chrono_shop_levels = {}
    for upgrade_id, cfg in CHRONO_SHOP_UPGRADES.items():
        raw_level = chrono_shop_levels.get(upgrade_id, 0)
        try:
            level = int(raw_level)
        except Exception:
            level = 0
        max_level = max(0, int(cfg.get("max_level", 0)))
        chrono_shop_levels[upgrade_id] = max(0, min(max_level, level))


def get_chrono_shop_level(upgrade_id):
    _normalize_chrono_shop_state()
    return int(chrono_shop_levels.get(str(upgrade_id), 0))


def chrono_shop_upgrade_cost(upgrade_id, level=None):
    cfg = CHRONO_SHOP_UPGRADES.get(str(upgrade_id))
    if not cfg:
        return 999999999
    current_level = get_chrono_shop_level(upgrade_id) if level is None else max(0, int(level))
    base_cost = max(1.0, float(cfg.get("base_cost", 1.0)))
    growth = max(1.01, float(cfg.get("growth", 1.6)))
    return max(1, int(math.floor(base_cost * (growth ** current_level))))


def get_chrono_shop_multiplier(upgrade_id):
    cfg = CHRONO_SHOP_UPGRADES.get(str(upgrade_id), {})
    if str(cfg.get("kind", "multiplier")) != "multiplier":
        return 1.0
    step = max(0.0, float(cfg.get("step", 0.0)))
    level = get_chrono_shop_level(upgrade_id)
    return 1.0 + (step * level)


def get_rift_event_delay_scale():
    cfg = CHRONO_SHOP_UPGRADES.get("rift_beacon", {})
    step = max(0.0, float(cfg.get("step", 0.0)))
    level = get_chrono_shop_level("rift_beacon")
    return max(0.42, 1.0 - (step * level))


def get_rift_event_delay_window_ms():
    scale = get_rift_event_delay_scale()
    min_delay = int(max(12_000, RIFT_EVENT_MIN_DELAY_MS * scale))
    max_delay = int(max(min_delay + 2_000, RIFT_EVENT_MAX_DELAY_MS * scale))
    return min_delay, max_delay


def is_rift_overdrive_active(now_ts=None):
    current_ts = float(now_ts) if now_ts is not None else time.time()
    return float(rift_overdrive_until_ts) > current_ts


def _paradox_upgrade_multiplier(upgrade_id):
    if _active_dimension_id() != CHRONO_RIFT_ID:
        return 1.0
    return float(get_chrono_shop_multiplier(upgrade_id))


def calculate_chrono_shard_reward(base_amount):
    base_value = max(0, int(base_amount))
    if base_value <= 0:
        return 0
    shard_mult = float(get_chrono_shop_multiplier("shard_magnet"))
    return max(1, int(round(base_value * shard_mult)))


def add_chrono_shards(amount, notify_player=False, reason=None):
    global chrono_shards
    gained = max(0, int(amount))
    if gained <= 0:
        return 0
    _normalize_chrono_shop_state()
    chrono_shards = max(0, int(chrono_shards)) + gained
    if bool(notify_player):
        reason_text = str(reason or "").strip()
        prefix = f"{reason_text}: " if reason_text else ""
        notify(f"⏳ {prefix}+{format_chrono_shards(gained)} Chrono Shards.")
    return gained


def spend_chrono_shards(amount):
    global chrono_shards
    cost = max(0, int(amount))
    _normalize_chrono_shop_state()
    if cost <= 0:
        return True
    if int(chrono_shards) < cost:
        return False
    chrono_shards = max(0, int(chrono_shards) - cost)
    return True


def get_prestige_shop_multiplier(upgrade_id):
    cfg = PRESTIGE_SHOP_UPGRADES.get(str(upgrade_id), {})
    if str(cfg.get("kind", "multiplier")) != "multiplier":
        return 1.0
    step = max(0.0, float(cfg.get("step", 0.0)))
    level = get_prestige_shop_level(upgrade_id)
    return 1.0 + (step * level)


def get_prestige_discount_multiplier():
    cfg = PRESTIGE_SHOP_UPGRADES.get("global_discount", {})
    step = max(0.0, float(cfg.get("step", 0.0)))
    level = get_prestige_shop_level("global_discount")
    raw_multiplier = 1.0 - (step * level)
    return max(0.25, raw_multiplier)


def get_prestige_points_gain_multiplier():
    return max(1.0, float(get_prestige_shop_multiplier("prestige_gain_bonus")))


def get_projected_prestige_gain_with_shop_bonus(state):
    state_obj = state if state is not None else economy_state
    projection = dict(economy_engine.projected_prestige_gain(state_obj))
    base_gain = max(0, int(projection.get("gain_points", 0)))
    gain_multiplier = get_prestige_points_gain_multiplier()
    boosted_gain = int(math.floor(base_gain * gain_multiplier))
    if base_gain > 0 and boosted_gain < 1:
        boosted_gain = 1
    current_points = max(0, int(getattr(state_obj, "prestige_points", 0)))
    total_after = current_points + boosted_gain
    current_mult = float(economy_engine.prestige_multiplier(current_points))
    post_mult = float(economy_engine.prestige_multiplier(total_after))
    gain_factor = (post_mult / current_mult) if current_mult > 0 else post_mult
    gain_percent = max(0.0, (gain_factor - 1.0) * 100.0)
    projection["base_gain_points"] = int(base_gain)
    projection["gain_points"] = int(boosted_gain)
    projection["total_points_after_reset"] = int(total_after)
    projection["current_multiplier"] = float(current_mult)
    projection["post_reset_multiplier"] = float(post_mult)
    projection["gain_factor"] = float(gain_factor)
    projection["gain_percent"] = float(gain_percent)
    projection["recommended_now"] = 1.5 <= float(gain_factor) <= 3.0
    projection["gain_multiplier"] = float(gain_multiplier)
    return projection


def get_prestige_upgrade_level_cap_bonus():
    cfg = PRESTIGE_SHOP_UPGRADES.get("upgrade_level_cap", {})
    level = get_prestige_shop_level("upgrade_level_cap")
    cap_step = max(0, int(cfg.get("cap_step", 0)))
    return max(0, int(level) * cap_step)


def get_upgrade_level_cap(upgrade_id):
    base_cap = int(economy_engine.upgrade_max_level(upgrade_id))
    if upgrade_id not in {"click_power", "crit_chance", "crit_power", "xp_boost"}:
        return base_cap
    return max(base_cap, base_cap + get_prestige_upgrade_level_cap_bonus())


def sync_legacy_economy_fields():
    global clicks, click_multiplier, upgrade_cost, offline_level, offline_upgrade_purchased
    global crit_chance_level, crit_power_level, xp_boost_level
    global crit_chance_max_level, crit_power_max_level, xp_boost_max_level
    economy_engine.normalize_state(economy_state)
    _normalize_prestige_shop_state()
    economy_state.click_upgrade_level = min(
        int(economy_state.click_upgrade_level),
        get_upgrade_level_cap("click_power"),
    )
    economy_state.crit_chance_level = min(
        int(economy_state.crit_chance_level),
        get_upgrade_level_cap("crit_chance"),
    )
    economy_state.crit_power_level = min(
        int(economy_state.crit_power_level),
        get_upgrade_level_cap("crit_power"),
    )
    economy_state.xp_boost_level = min(
        int(economy_state.xp_boost_level),
        get_upgrade_level_cap("xp_boost"),
    )
    economy_state.lifetime_cookies = max(economy_state.lifetime_cookies, economy_state.cookies)
    clicks = int(max(0, economy_state.cookies))
    click_multiplier = economy_engine.click_upgrade_multiplier(economy_state.click_upgrade_level)
    upgrade_cost = economy_engine.next_upgrade_cost("click_power", economy_state.click_upgrade_level)
    crit_chance_level = int(economy_state.crit_chance_level)
    crit_power_level = int(economy_state.crit_power_level)
    xp_boost_level = int(economy_state.xp_boost_level)
    crit_chance_max_level = get_upgrade_level_cap("crit_chance")
    crit_power_max_level = get_upgrade_level_cap("crit_power")
    xp_boost_max_level = get_upgrade_level_cap("xp_boost")
    offline_level = int(round(economy_engine.total_passive_cps(economy_state)))
    offline_upgrade_purchased = offline_level > 0


def _sync_cookie_fields_fast():
    global clicks
    economy_state.cookies = max(0.0, float(economy_state.cookies))
    economy_state.lifetime_cookies = max(float(economy_state.lifetime_cookies), float(economy_state.cookies))
    clicks = int(economy_state.cookies)


def add_cookies(amount, count_lifetime=True, apply_event_multiplier=True):
    if amount <= 0:
        return 0
    gain_value = float(amount)
    if apply_event_multiplier and is_nagyapa_blessing_active():
        gain_value *= NAGYAPA_BLESSING_GAIN_MULTIPLIER
    gain = int(round(gain_value))
    if gain <= 0:
        gain = 1
    economy_state.cookies = max(0.0, economy_state.cookies + gain)
    if count_lifetime:
        economy_state.lifetime_cookies = max(0.0, economy_state.lifetime_cookies + gain)
    _sync_cookie_fields_fast()
    return gain


def spend_cookies(amount):
    spend = int(max(0, amount))
    if spend > int(economy_state.cookies):
        return False
    economy_state.cookies = max(0.0, economy_state.cookies - spend)
    _sync_cookie_fields_fast()
    return True


def _seconds_remaining(end_ts):
    return max(0, int(math.ceil(float(end_ts) - time.time())))


def is_crit_frenzy_active(now_ts=None):
    current_ts = time.time() if now_ts is None else float(now_ts)
    return crit_frenzy_until_ts > current_ts


def is_festival_active(now_ts=None):
    current_ts = time.time() if now_ts is None else float(now_ts)
    return festival_until_ts > current_ts


def is_nagyapa_blessing_active(now_ts=None):
    current_ts = time.time() if now_ts is None else float(now_ts)
    return nagyapa_blessing_until_ts > current_ts


def is_xp_frenzy_active(now_ts=None):
    current_ts = time.time() if now_ts is None else float(now_ts)
    return xp_frenzy_until_ts > current_ts


def is_level_click_burst_active(now_ts=None):
    current_ts = time.time() if now_ts is None else float(now_ts)
    return level_click_burst_until_ts > current_ts


def is_level_cps_burst_active(now_ts=None):
    current_ts = time.time() if now_ts is None else float(now_ts)
    return level_cps_burst_until_ts > current_ts


def get_momentum_ratio():
    return _clamp01(float(momentum_value) / MOMENTUM_MAX)


def get_momentum_click_multiplier():
    return 1.0 + (MOMENTUM_CLICK_BONUS_MAX * get_momentum_ratio())


def get_momentum_passive_multiplier():
    return 1.0 + (MOMENTUM_PASSIVE_BONUS_MAX * get_momentum_ratio())


def update_click_power_state(now_ts=None, click_registered=False, is_crit=False):
    global momentum_value, momentum_last_update_ts, momentum_last_click_ts

    now = time.time() if now_ts is None else float(now_ts)
    if momentum_last_update_ts <= 0.0:
        momentum_last_update_ts = now
    if momentum_last_click_ts <= 0.0:
        momentum_last_click_ts = now

    dt = max(0.0, min(1.0, now - momentum_last_update_ts))
    momentum_last_update_ts = now
    before_momentum = float(momentum_value)

    if (now - momentum_last_click_ts) > MOMENTUM_DECAY_GRACE_SEC and dt > 0.0:
        momentum_value = max(0.0, momentum_value - (MOMENTUM_DECAY_PER_SEC * dt))

    if click_registered:
        momentum_last_click_ts = now
        momentum_value = min(MOMENTUM_MAX, momentum_value + MOMENTUM_GAIN_PER_CLICK)

    momentum_value = max(0.0, min(MOMENTUM_MAX, momentum_value))
    return abs(momentum_value - before_momentum) > 1e-6


def has_nagyapa_set_equipped():
    skin_match = str(current_skin or "").strip().lower() == "hiller"
    background_match = str(current_background or "").strip().lower() == "nagyapazaszlo"
    return skin_match and background_match


def has_gambling_theme_set_equipped():
    song_match = (
        str(current_song or "").strip().lower() == str(GAMBLING_THEME_REQUIRED_SONG).strip().lower()
    )
    skin_match = (
        str(current_skin or "").strip().lower() == str(GAMBLING_THEME_REQUIRED_SKIN).strip().lower()
    )
    background_match = (
        str(current_background or "").strip().lower()
        == str(GAMBLING_THEME_REQUIRED_BACKGROUND).strip().lower()
    )
    return song_match and skin_match and background_match


def get_purchase_cost_multiplier(now_ts=None, include_prestige_discount=True):
    multiplier = 1.0
    if is_festival_active(now_ts):
        multiplier *= FESTIVAL_COST_MULTIPLIER
    if bad_luck_purchases_remaining > 0:
        multiplier *= BAD_LUCK_COST_MULTIPLIER
    if include_prestige_discount:
        multiplier *= get_prestige_discount_multiplier()
    multiplier *= _active_dimension_modifier("purchase_cost_multiplier", 1.0)
    return multiplier


def apply_purchase_price_modifiers(base_cost, include_prestige_discount=True):
    base = int(max(0, base_cost))
    if base <= 0:
        return 0
    adjusted = int(round(base * get_purchase_cost_multiplier(include_prestige_discount=include_prestige_discount)))
    return max(1, adjusted)


def _normalize_buy_mode(mode_key):
    normalized = str(mode_key or "").strip().lower()
    if normalized not in BUY_MODE_ORDER:
        return "x1"
    return normalized


def _buy_mode_target(mode_key, remaining=None):
    normalized = _normalize_buy_mode(mode_key)
    target = BUY_MODE_TARGETS.get(normalized, 1)
    if target is None:
        return None
    if remaining is None:
        return int(target)
    return max(0, min(int(target), int(max(0, remaining))))


def _buy_mode_display(mode_key):
    normalized = _normalize_buy_mode(mode_key)
    return BUY_MODE_LABELS.get(normalized, "x1")


def _set_buy_mode_status_text(mode_key):
    buy_mode_status_var.set(f"Bulk Buy: {_buy_mode_display(mode_key)}")


def _preview_price_with_flags(base_cost, festival_active, bad_luck_left, include_prestige_discount=True):
    base = int(max(0, base_cost))
    if base <= 0:
        return 0
    multiplier = 1.0
    if festival_active:
        multiplier *= FESTIVAL_COST_MULTIPLIER
    if int(bad_luck_left) > 0:
        multiplier *= BAD_LUCK_COST_MULTIPLIER
    if include_prestige_discount:
        multiplier *= get_prestige_discount_multiplier()
    multiplier *= _active_dimension_modifier("purchase_cost_multiplier", 1.0)
    return max(1, int(round(base * multiplier)))


def _simulate_building_bundle_cost(tier_id, start_owned, quantity, festival_active, bad_luck_start):
    total_cost = 0
    bad_luck_left = max(0, int(bad_luck_start))
    for offset in range(max(0, int(quantity))):
        base_cost = economy_engine.next_building_cost(tier_id, int(start_owned) + offset)
        step_cost = _preview_price_with_flags(base_cost, festival_active, bad_luck_left)
        total_cost += step_cost
        if bad_luck_left > 0:
            bad_luck_left -= 1
    return int(total_cost)


def _simulate_upgrade_bundle_cost(upgrade_id, start_level, quantity, festival_active, bad_luck_start):
    total_cost = 0
    bad_luck_left = max(0, int(bad_luck_start))
    for offset in range(max(0, int(quantity))):
        base_cost = economy_engine.next_upgrade_cost(upgrade_id, int(start_level) + offset)
        step_cost = _preview_price_with_flags(base_cost, festival_active, bad_luck_left)
        total_cost += step_cost
        if bad_luck_left > 0:
            bad_luck_left -= 1
    return int(total_cost)


def _current_upgrade_level(upgrade_id):
    level_by_id = {
        "click_power": economy_state.click_upgrade_level,
        "crit_chance": economy_state.crit_chance_level,
        "crit_power": economy_state.crit_power_level,
        "xp_boost": economy_state.xp_boost_level,
    }
    return int(level_by_id.get(upgrade_id, 0))


def get_crit_chance_cap(max_level_hint=None):
    base_cap = float(CRIT_CHANCE_CAP)
    base = float(CRIT_CLICK_CHANCE)
    step = float(CRIT_CHANCE_STEP)
    if step <= 0.0:
        return max(0.0, min(1.0, base_cap))
    if max_level_hint is None:
        max_level_hint = get_upgrade_level_cap("crit_chance")
    cap_level = max(0, int(max_level_hint))
    scaled_cap = base + (cap_level * step)
    return max(0.0, min(1.0, max(base_cap, scaled_cap)))


def _crit_chance_effective_cap_level(max_level_hint=None):
    if max_level_hint is None:
        max_level_hint = get_upgrade_level_cap("crit_chance")
    base = float(CRIT_CLICK_CHANCE)
    step = float(CRIT_CHANCE_STEP)
    cap = float(get_crit_chance_cap(max_level_hint=max_level_hint))
    if step <= 0.0 or cap <= base:
        effective = 0
    else:
        # Small epsilon avoids float precision drifting one level below the true cap boundary.
        effective = int(max(0, math.floor(((cap - base) / step) + 1e-9)))
    if max_level_hint is None:
        return effective
    return min(int(max_level_hint), effective)


def _crit_chance_level_has_effect(level_num):
    lvl = max(0, int(level_num))
    base = float(CRIT_CLICK_CHANCE)
    step = float(CRIT_CHANCE_STEP)
    cap = float(get_crit_chance_cap())
    current_value = min(cap, base + (lvl * step))
    next_value = min(cap, base + ((lvl + 1) * step))
    return (next_value - current_value) > 1e-9


def _crit_chance_for_state(state_obj):
    lvl = max(0, int(getattr(state_obj, "crit_chance_level", 0)))
    base = float(CRIT_CLICK_CHANCE)
    step = float(CRIT_CHANCE_STEP)
    cap = float(get_crit_chance_cap())
    return max(0.0, min(cap, base + (lvl * step)))


def _clone_economy_state():
    return PlayerEconomyState.from_dict(economy_state.to_dict(), economy_engine.building_ids)


def _state_passive_cps_with_events(state):
    cps_value = float(economy_engine.total_passive_cps(state))
    cps_value *= _active_dimension_modifier("passive_cps_multiplier", 1.0)
    if is_level_cps_burst_active():
        cps_value *= LEVEL_CPS_BURST_MULTIPLIER
    cps_value *= get_momentum_passive_multiplier()
    return max(0.0, cps_value)


def _state_expected_click_gain(state):
    base_click = float(economy_engine.click_value(state))
    base_click *= _active_dimension_modifier("click_value_multiplier", 1.0)
    if is_level_click_burst_active():
        base_click *= LEVEL_CLICK_BURST_MULTIPLIER
    base_click *= get_momentum_click_multiplier()
    crit_chance = 1.0 if is_crit_frenzy_active() else float(_crit_chance_for_state(state))
    crit_multiplier = max(1.0, float(economy_engine.crit_multiplier(state)))
    expected_crit_factor = 1.0 + (crit_chance * (crit_multiplier - 1.0))
    gain = base_click * expected_crit_factor * get_cookie_gain_event_multiplier()
    return max(1.0, gain)


def _state_total_cps_with_events(state, click_rate=None):
    if click_rate is None:
        click_rate = get_recent_click_rate()
    hand_cps = max(0.0, float(click_rate)) * _state_expected_click_gain(state)
    return _state_passive_cps_with_events(state) + hand_cps


def _preview_building_bundle_cps_gain(tier_id, quantity):
    qty = max(0, int(quantity))
    if qty <= 0:
        return 0.0
    click_rate = get_recent_click_rate()
    before = _state_total_cps_with_events(economy_state, click_rate=click_rate)
    cloned = _clone_economy_state()
    cloned.buildings[tier_id] = int(cloned.buildings.get(tier_id, 0)) + qty
    after = _state_total_cps_with_events(cloned, click_rate=click_rate)
    return max(0.0, after - before)


def _preview_upgrade_bundle_cps_gain(upgrade_id, quantity):
    qty = max(0, int(quantity))
    if qty <= 0:
        return 0.0
    click_rate = get_recent_click_rate()
    before = _state_total_cps_with_events(economy_state, click_rate=click_rate)
    cloned = _clone_economy_state()
    if upgrade_id == "click_power":
        cloned.click_upgrade_level += qty
    elif upgrade_id == "crit_chance":
        cloned.crit_chance_level += qty
    elif upgrade_id == "crit_power":
        cloned.crit_power_level += qty
    elif upgrade_id == "xp_boost":
        cloned.xp_boost_level += qty
    else:
        return 0.0
    after = _state_total_cps_with_events(cloned, click_rate=click_rate)
    return max(0.0, after - before)


def _preview_upgrade_bundle_stat_gain(upgrade_id, quantity):
    qty = max(0, int(quantity))
    if qty <= 0:
        return None

    current_level = _current_upgrade_level(upgrade_id)
    max_level = int(get_upgrade_level_cap(upgrade_id))
    actual_qty = max(0, min(qty, max_level - current_level))
    if actual_qty <= 0:
        return "MAX"

    before = _clone_economy_state()
    after = _clone_economy_state()
    if upgrade_id == "click_power":
        after.click_upgrade_level += actual_qty
        before_value = float(economy_engine.click_upgrade_multiplier(before.click_upgrade_level))
        after_value = float(economy_engine.click_upgrade_multiplier(after.click_upgrade_level))
        delta = max(0.0, after_value - before_value)
        return "Cap reached" if delta <= 1e-6 else f"+x{delta:.2f} click value"

    if upgrade_id == "crit_chance":
        after.crit_chance_level += actual_qty
        before_pct = float(_crit_chance_for_state(before) * 100.0)
        after_pct = float(_crit_chance_for_state(after) * 100.0)
        delta_pct = max(0.0, after_pct - before_pct)
        return "Cap reached" if delta_pct <= 1e-6 else f"+{delta_pct:.1f}% crit chance"

    if upgrade_id == "crit_power":
        after.crit_power_level += actual_qty
        before_mult = float(economy_engine.crit_multiplier(before))
        after_mult = float(economy_engine.crit_multiplier(after))
        delta = max(0.0, after_mult - before_mult)
        return "Cap reached" if delta <= 1e-6 else f"+x{delta:.2f} crit power"

    if upgrade_id == "xp_boost":
        after.xp_boost_level += actual_qty
        before_mult = float(economy_engine.xp_gain_multiplier(before))
        after_mult = float(economy_engine.xp_gain_multiplier(after))
        delta_pct = max(0.0, (after_mult - before_mult) * 100.0)
        if delta_pct <= 1e-6:
            return "MAX"
        if delta_pct >= 100.0:
            return f"+{delta_pct:.0f}% XP gain"
        return f"+{delta_pct:.1f}% XP gain"

    return None


def _format_cps_gain(cps_gain):
    gain = max(0.0, float(cps_gain))
    if gain >= 100.0:
        return f"+{format_cookies(int(round(gain)))} CPS"
    return f"+{gain:.2f} CPS"


def _preview_building_bulk_plan(tier_id, mode_key=None, budget=None, max_preview_steps=220):
    mode = _normalize_buy_mode(mode_key if mode_key is not None else buy_mode)
    available = max(0, int(clicks if budget is None else budget))
    owned = int(economy_state.buildings.get(tier_id, 0))
    max_owned = economy_engine.building_max_owned(tier_id)
    remaining_capacity = economy_engine.building_remaining_capacity(economy_state, tier_id)
    festival_active = is_festival_active()
    bad_luck_start = max(0, int(bad_luck_purchases_remaining))
    target = _buy_mode_target(mode, remaining=remaining_capacity)
    if mode == "max" and remaining_capacity is not None:
        target = max(0, int(remaining_capacity))

    first_cost = 0
    if remaining_capacity is None or remaining_capacity > 0:
        first_cost = _preview_price_with_flags(
            economy_engine.next_building_cost(tier_id, owned),
            festival_active,
            bad_luck_start,
        )
    plan = {
        "mode": mode,
        "target_qty": target,
        "affordable_qty": 0,
        "total_cost": 0,
        "can_buy": False,
        "missing_cookies": 0,
        "truncated": False,
        "first_cost": first_cost,
        "max_owned": max_owned,
        "remaining_capacity": remaining_capacity,
        "is_capped": bool(remaining_capacity is not None and remaining_capacity <= 0),
    }

    if remaining_capacity is not None and remaining_capacity <= 0:
        return plan

    if target is None:
        bad_luck_left = bad_luck_start
        remaining = available
        qty = 0
        total_cost = 0
        limit = max(1, int(max_preview_steps))
        while qty < limit:
            step_cost = _preview_price_with_flags(
                economy_engine.next_building_cost(tier_id, owned + qty),
                festival_active,
                bad_luck_left,
            )
            if remaining < step_cost:
                break
            remaining -= step_cost
            total_cost += step_cost
            qty += 1
            if bad_luck_left > 0:
                bad_luck_left -= 1
        plan["affordable_qty"] = int(qty)
        plan["total_cost"] = int(total_cost)
        plan["can_buy"] = qty > 0
        plan["missing_cookies"] = 0 if qty > 0 else int(first_cost)
        if qty >= limit:
            step_cost = _preview_price_with_flags(
                economy_engine.next_building_cost(tier_id, owned + qty),
                festival_active,
                bad_luck_left,
            )
            plan["truncated"] = remaining >= step_cost
        return plan

    desired_qty = int(max(0, target))
    if remaining_capacity is not None:
        desired_qty = min(desired_qty, max(0, int(remaining_capacity)))
    bundle_cost = _simulate_building_bundle_cost(
        tier_id,
        owned,
        desired_qty,
        festival_active,
        bad_luck_start,
    )
    bad_luck_left = bad_luck_start
    remaining = available
    affordable_qty = 0
    for offset in range(desired_qty):
        step_cost = _preview_price_with_flags(
            economy_engine.next_building_cost(tier_id, owned + offset),
            festival_active,
            bad_luck_left,
        )
        if remaining < step_cost:
            break
        remaining -= step_cost
        affordable_qty += 1
        if bad_luck_left > 0:
            bad_luck_left -= 1
    plan["target_qty"] = int(desired_qty)
    plan["affordable_qty"] = int(affordable_qty)
    if mode == "max":
        plan["total_cost"] = int(
            _simulate_building_bundle_cost(
                tier_id,
                owned,
                affordable_qty,
                festival_active,
                bad_luck_start,
            )
        )
        plan["can_buy"] = affordable_qty > 0
        plan["missing_cookies"] = 0 if affordable_qty > 0 else int(first_cost)
    else:
        plan["total_cost"] = int(bundle_cost)
        plan["can_buy"] = affordable_qty >= desired_qty and desired_qty > 0
        plan["missing_cookies"] = max(0, int(bundle_cost - available))
    return plan


def _preview_upgrade_bulk_plan(upgrade_id, mode_key=None, budget=None):
    mode = _normalize_buy_mode(mode_key if mode_key is not None else buy_mode)
    available = max(0, int(clicks if budget is None else budget))
    current_level = _current_upgrade_level(upgrade_id)
    configured_max_level = int(get_upgrade_level_cap(upgrade_id))
    max_level = int(configured_max_level)
    blocked_reason = ""
    if str(upgrade_id) == "crit_chance":
        max_level = int(_crit_chance_effective_cap_level(configured_max_level))
        if current_level >= max_level and current_level < configured_max_level:
            blocked_reason = f"Hard cap reached ({get_crit_chance_cap(max_level_hint=configured_max_level) * 100.0:.1f}% crit chance)."
    remaining_levels = max(0, max_level - current_level)
    festival_active = is_festival_active()
    bad_luck_start = max(0, int(bad_luck_purchases_remaining))
    target = _buy_mode_target(mode, remaining=remaining_levels)

    first_cost = 0
    if remaining_levels > 0:
        first_cost = _preview_price_with_flags(
            economy_engine.next_upgrade_cost(upgrade_id, current_level),
            festival_active,
            bad_luck_start,
        )
    plan = {
        "mode": mode,
        "target_qty": target,
        "affordable_qty": 0,
        "total_cost": 0,
        "can_buy": False,
        "missing_cookies": 0,
        "truncated": False,
        "first_cost": first_cost,
        "blocked_reason": blocked_reason,
    }
    if remaining_levels <= 0:
        return plan

    if target is None:
        target = remaining_levels
    desired_qty = int(max(0, target))
    bundle_cost = _simulate_upgrade_bundle_cost(
        upgrade_id,
        current_level,
        desired_qty,
        festival_active,
        bad_luck_start,
    )
    bad_luck_left = bad_luck_start
    remaining = available
    affordable_qty = 0
    for offset in range(desired_qty):
        step_cost = _preview_price_with_flags(
            economy_engine.next_upgrade_cost(upgrade_id, current_level + offset),
            festival_active,
            bad_luck_left,
        )
        if remaining < step_cost:
            break
        remaining -= step_cost
        affordable_qty += 1
        if bad_luck_left > 0:
            bad_luck_left -= 1
    plan["target_qty"] = desired_qty
    plan["affordable_qty"] = int(affordable_qty)
    plan["total_cost"] = int(bundle_cost if mode != "max" else _simulate_upgrade_bundle_cost(
        upgrade_id,
        current_level,
        affordable_qty,
        festival_active,
        bad_luck_start,
    ))
    plan["can_buy"] = affordable_qty > 0 if mode == "max" else (affordable_qty >= desired_qty and desired_qty > 0)
    plan["missing_cookies"] = (
        max(0, int(bundle_cost - available))
        if mode != "max"
        else (0 if affordable_qty > 0 else int(first_cost))
    )
    return plan


def _build_bulk_button_text(item_name, plan):
    mode = _normalize_buy_mode(plan.get("mode", "x1"))
    total_cost_text = format_cookies(int(plan.get("total_cost", 0)))
    if mode == "max":
        qty = int(plan.get("affordable_qty", 0))
        qty_label = f"{qty}+" if bool(plan.get("truncated", False)) and qty > 0 else str(qty)
        if qty <= 0:
            return f"Buy Max {item_name}"
        return f"Buy Max {item_name} ({qty_label} | {total_cost_text})"
    if mode == "x1":
        return f"Buy {item_name} ({total_cost_text})"
    return f"Buy {mode.upper()} {item_name} ({total_cost_text})"


def _preview_qty_for_plan(plan):
    mode = _normalize_buy_mode(plan.get("mode", buy_mode))
    if mode == "max":
        return max(1, int(max(0, plan.get("affordable_qty", 0))))
    target_qty = plan.get("target_qty", 1)
    try:
        qty = int(target_qty)
    except Exception:
        qty = int(max(0, plan.get("affordable_qty", 0)))
    return max(1, qty)


def _preview_cost_for_plan(plan):
    total_cost = int(max(0, plan.get("total_cost", 0)))
    if total_cost > 0:
        return total_cost
    return max(1, int(max(0, plan.get("first_cost", 1))))


def _set_info_second_line(info_text, second_line):
    lines = str(info_text).splitlines()
    if not lines:
        lines = [""]
    if len(lines) >= 2:
        lines[1] = str(second_line)
    else:
        lines.append(str(second_line))
    return "\n".join(lines)


def _build_scaled_next_info_line(model, plan):
    qty = _preview_qty_for_plan(plan)
    cost_value = _preview_cost_for_plan(plan)
    next_label = "Next" if qty == 1 else f"Next (x{qty})"
    if model.item_type == "building":
        cps_gain = _preview_building_bundle_cps_gain(model.item_id, qty)
        line = f"{next_label}: {_format_cps_gain(cps_gain)} | Cost: {format_cookies(cost_value)}"
        original_lines = str(model.info_text).splitlines()
        if len(original_lines) >= 2 and "One-time build" in original_lines[1]:
            line = f"One-time build | {line}"
        return line

    stat_gain = _preview_upgrade_bundle_stat_gain(model.item_id, qty) or "MAX"
    return f"{next_label}: {stat_gain} | Cost: {format_cookies(cost_value)}"


def _refresh_buy_mode_selector_visuals():
    selected_mode = _normalize_buy_mode(buy_mode)
    for mode_key, button_widget in list(buy_mode_buttons.items()):
        if button_widget is None or not button_widget.winfo_exists():
            continue
        active = _normalize_buy_mode(mode_key) == selected_mode
        target_bg = "#2563eb" if active else "#dbeafe"
        target_fg = "#eff6ff" if active else "#1e293b"
        target_border = "#1d4ed8" if active else "#bfdbfe"
        hover_bg = "#1d4ed8" if active else "#bfdbfe"
        hover_fg = "#eff6ff" if active else "#1e293b"
        try:
            button_widget.config(
                bg=target_bg,
                fg=target_fg,
                activebackground=hover_bg,
                activeforeground=hover_fg,
                highlightbackground=target_border,
                state="normal",
            )
        except Exception:
            pass


def _bind_buy_mode_button_hover(button_widget, mode_key):
    if button_widget is None or not button_widget.winfo_exists():
        return
    if getattr(button_widget, "_buy_mode_hover_bound", False):
        return

    normalized_mode = _normalize_buy_mode(mode_key)

    def on_enter(_event):
        if _normalize_buy_mode(buy_mode) == normalized_mode:
            return
        try:
            button_widget.config(bg="#bfdbfe", highlightbackground="#93c5fd")
        except Exception:
            pass

    def on_leave(_event):
        _refresh_buy_mode_selector_visuals()

    button_widget.bind("<Enter>", on_enter, add="+")
    button_widget.bind("<Leave>", on_leave, add="+")
    button_widget._buy_mode_hover_bound = True


def set_buy_mode(mode_key, announce=False, refresh_ui=True, persist=False):
    global buy_mode
    normalized = _normalize_buy_mode(mode_key)
    if normalized == buy_mode:
        _set_buy_mode_status_text(normalized)
        _refresh_buy_mode_selector_visuals()
        return
    buy_mode = normalized
    _set_buy_mode_status_text(normalized)
    _refresh_buy_mode_selector_visuals()
    if announce:
        notify(f"Bulk buy mode: {_buy_mode_display(normalized)}")
    if refresh_ui:
        update_display(force_panel_refresh=True)
    if persist:
        schedule_save(400)


def format_price_with_modifiers(base_cost, include_prestige_discount=True):
    base = int(max(0, base_cost))
    adjusted = apply_purchase_price_modifiers(base, include_prestige_discount=include_prestige_discount)
    if adjusted == base:
        return f"{format_cookies(adjusted)} cookies", adjusted
    return (
        f"{format_cookies(adjusted)} cookies (base {format_cookies(base)})",
        adjusted,
    )


def consume_bad_luck_purchase(silent=False):
    global bad_luck_purchases_remaining
    if bad_luck_purchases_remaining <= 0:
        return
    bad_luck_purchases_remaining = max(0, bad_luck_purchases_remaining - 1)
    if not silent:
        if bad_luck_purchases_remaining > 0:
            notify(f"💔 Bad Luck remains for {bad_luck_purchases_remaining} purchase(s).")
        else:
            play_sfx("event_bad_luck_end")
            notify("💔 Bad Luck ended. Prices returned to normal.")


def active_event_status_parts():
    parts = []
    if is_crit_frenzy_active():
        parts.append(f"Crit Frenzy {_seconds_remaining(crit_frenzy_until_ts)}s")
    if is_festival_active():
        parts.append(f"Festival -50% {_seconds_remaining(festival_until_ts)}s")
    if is_xp_frenzy_active():
        parts.append(f"XP Frenzy x2 {_seconds_remaining(xp_frenzy_until_ts)}s")
    if bad_luck_purchases_remaining > 0:
        parts.append(f"Bad Luck +50% ({bad_luck_purchases_remaining} buys)")
    if is_nagyapa_blessing_active():
        parts.append(f"Nagyapa +25% {_seconds_remaining(nagyapa_blessing_until_ts)}s")
    if is_level_click_burst_active():
        parts.append(f"Click Burst +50% {_seconds_remaining(level_click_burst_until_ts)}s")
    if is_level_cps_burst_active():
        parts.append(f"CPS Burst +25% {_seconds_remaining(level_cps_burst_until_ts)}s")
    if _active_dimension_id() == CHRONO_RIFT_ID and is_rift_overdrive_active():
        parts.append(f"Rift Overdrive +35% {_seconds_remaining(rift_overdrive_until_ts)}s")
    return parts


def active_event_badge_parts():
    badges = []
    if is_crit_frenzy_active():
        badges.append(f"Crit {_seconds_remaining(crit_frenzy_until_ts)}s")
    if is_festival_active():
        badges.append(f"Festival {_seconds_remaining(festival_until_ts)}s")
    if is_xp_frenzy_active():
        badges.append(f"XP x2 {_seconds_remaining(xp_frenzy_until_ts)}s")
    if bad_luck_purchases_remaining > 0:
        badges.append(f"Bad Luck {bad_luck_purchases_remaining} buys")
    if is_nagyapa_blessing_active():
        badges.append(f"Blessing {_seconds_remaining(nagyapa_blessing_until_ts)}s")
    if is_level_click_burst_active():
        badges.append(f"Click Burst {_seconds_remaining(level_click_burst_until_ts)}s")
    if is_level_cps_burst_active():
        badges.append(f"CPS Burst {_seconds_remaining(level_cps_burst_until_ts)}s")
    if _active_dimension_id() == CHRONO_RIFT_ID and is_rift_overdrive_active():
        badges.append(f"Rift +35% {_seconds_remaining(rift_overdrive_until_ts)}s")
    return badges


def refresh_active_event_counter_visual():
    global active_event_visual_signature, active_event_visual_apply_count, active_event_visual_skip_count
    if active_event_counter_label is None:
        return
    badges = active_event_badge_parts()
    if badges:
        target_bg = "#fef3c7"
        target_fg = "#92400e"
        target_border = "#facc15"
        icon_key = "event_active"
    else:
        target_bg = UI_CARD
        target_fg = UI_TEXT_MUTED
        target_border = UI_BORDER
        icon_key = "event_idle"
    signature = (
        tuple(badges),
        target_bg,
        target_fg,
        target_border,
        icon_key,
    )
    if not COOKIE_DISABLE_UI_GATING and signature == active_event_visual_signature:
        active_event_visual_skip_count += 1
        return
    active_event_visual_signature = signature
    active_event_visual_apply_count += 1
    try:
        active_event_counter_label.config(
            bg=target_bg,
            fg=target_fg,
            highlightthickness=1,
            highlightbackground=target_border,
            padx=8,
            pady=4,
        )
    except Exception:
        pass
    if active_event_counter_icon_label is not None:
        set_icon = globals().get("_set_status_icon_label")
        if callable(set_icon):
            set_icon(active_event_counter_icon_label, icon_key, bg=target_bg)


def format_event_status_suffix():
    parts = active_event_status_parts()
    if not parts:
        return ""
    return " | " + " | ".join(parts)


def _friendly_online_refresh_text():
    return _build_friendly_online_refresh_text(
        sync_in_progress=bool(playfab_sync_in_progress),
        last_sync_error=playfab_last_sync_error,
        last_success_sync_ts=float(playfab_last_success_sync_ts),
        format_duration_compact=_format_duration_compact,
        now_ts=time.time(),
    )


def _format_purchase_event_impact_line(item_type, item_id):
    parts = []

    # Price events affect both buildings and upgrades.
    if is_festival_active():
        parts.append("Festival: -50% price")
    if bad_luck_purchases_remaining > 0:
        parts.append(f"Bad Luck: +50% price ({int(bad_luck_purchases_remaining)} left)")

    item_type_norm = str(item_type or "").strip().lower()
    item_id_norm = str(item_id or "").strip().lower()

    # Income/output events are shown only where they are directly relevant.
    if item_type_norm == "building":
        if is_level_cps_burst_active():
            parts.append("CPS Burst: +25% passive")
        if _active_dimension_id() == CHRONO_RIFT_ID and is_rift_overdrive_active():
            parts.append("Rift Overdrive: +35% output")
        if is_nagyapa_blessing_active():
            parts.append("Nagyapa: +25% cookies")
    elif item_type_norm == "upgrade":
        if item_id_norm in {"click_power", "crit_chance", "crit_power"}:
            if is_level_click_burst_active():
                parts.append("Click Burst: +50% click gain")
            if _active_dimension_id() == CHRONO_RIFT_ID and is_rift_overdrive_active():
                parts.append("Rift Overdrive: +35% click value")
            if is_nagyapa_blessing_active():
                parts.append("Nagyapa: +25% cookies")
        if item_id_norm == "crit_chance" and is_crit_frenzy_active():
            parts.append("Crit Frenzy: chance fixed at 100%")
        if item_id_norm == "xp_boost" and is_xp_frenzy_active():
            parts.append("XP Frenzy: x2 XP gain")

    if not parts:
        return ""
    compact_parts = parts[:3]
    if len(parts) > len(compact_parts):
        compact_parts.append(f"+{len(parts) - len(compact_parts)} more")
    return "Event: " + " | ".join(compact_parts)


def get_active_event_counter_text():
    badges = active_event_badge_parts()
    if not badges:
        return "Active Event: none"
    if len(badges) == 1:
        return f"Active Event: {badges[0]}"
    return "Active Events: " + "  |  ".join(badges)


def get_effective_click_value():
    value = float(economy_engine.click_value(economy_state))
    value *= _active_dimension_modifier("click_value_multiplier", 1.0)
    value *= _paradox_upgrade_multiplier("phase_tapper")
    if _active_dimension_id() == CHRONO_RIFT_ID and is_rift_overdrive_active():
        value *= RIFT_OVERDRIVE_MULTIPLIER
    if is_level_click_burst_active():
        value *= LEVEL_CLICK_BURST_MULTIPLIER
    value *= get_momentum_click_multiplier()
    return max(1.0, value)


def pick_level_burst_type(level_num):
    # Alternating burst pattern keeps milestone rewards varied and predictable.
    return "click" if ((int(level_num) // 10) % 2 == 1) else "cps"


def activate_level_burst_reward(level_num):
    global level_click_burst_until_ts, level_cps_burst_until_ts
    burst_type = pick_level_burst_type(level_num)
    expires_at = time.time() + LEVEL_BURST_DURATION_SEC

    if burst_type == "click":
        level_click_burst_until_ts = max(level_click_burst_until_ts, expires_at)
        queue_level_reward_toast(
            "Click Burst",
            f"+50% click gain for {LEVEL_BURST_DURATION_SEC}s.",
            icon="⚡",
            accent="#f59e0b",
            header_fg="#fde68a",
        )
        notify(f"⚡ Level reward: Click Burst active for {LEVEL_BURST_DURATION_SEC}s.")
    else:
        level_cps_burst_until_ts = max(level_cps_burst_until_ts, expires_at)
        queue_level_reward_toast(
            "CPS Burst",
            f"+25% passive CPS for {LEVEL_BURST_DURATION_SEC}s.",
            icon="🚀",
            accent="#38bdf8",
            header_fg="#bae6fd",
        )
        notify(f"🚀 Level reward: CPS Burst active for {LEVEL_BURST_DURATION_SEC}s.")

    return burst_type


def _run_async_task(task_fn, on_success=None, on_error=None):
    """Run blocking network tasks without freezing Tk UI."""
    def runner():
        try:
            result = task_fn()
        except Exception as exc:
            if on_error is not None:
                try:
                    root.after(0, lambda err=exc: on_error(err))
                except Exception:
                    pass
            else:
                try:
                    root.after(0, lambda err=exc: notify(f"Network error: {err}"))
                except Exception:
                    pass
            return
        if on_success is not None:
            try:
                root.after(0, lambda value=result: on_success(value))
            except Exception:
                pass

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()


def _current_app_version():
    try:
        version = str(getattr(app_build_info, "version", "") or "").strip()
    except Exception:
        version = ""
    if not version:
        version = "0.0.0"
    return version.lstrip("vV")


def _split_version_tokens(value):
    from updater import split_version_tokens

    return split_version_tokens(value)


def _compare_versions(left, right):
    from updater import compare_versions

    return compare_versions(left, right)


def _format_bytes_compact(size_bytes):
    from updater import format_bytes_compact

    return format_bytes_compact(size_bytes)


def _normalize_update_manifest(payload):
    from updater import normalize_update_manifest

    return normalize_update_manifest(payload)


def _staged_update_path_for_version(version):
    from updater import staged_update_path_for_version

    return staged_update_path_for_version(
        version,
        update_cache_dir=UPDATE_CACHE_DIR,
        app_id=APP_ID,
    )


def _compute_sha256_file(path):
    from updater import compute_sha256_file

    return compute_sha256_file(path)


def _current_exe_path():
    from updater import current_exe_path

    return current_exe_path(
        is_frozen=bool(getattr(sys, "frozen", False)),
        executable_path=getattr(sys, "executable", ""),
    )


def _is_manifest_payload_same_as_running_binary(manifest):
    from updater import is_manifest_payload_same_as_running_binary

    return is_manifest_payload_same_as_running_binary(
        manifest,
        current_exe_resolver=_current_exe_path,
        hash_file=_compute_sha256_file,
    )


def _fetch_update_manifest():
    if not AUTO_UPDATE_ENABLED:
        raise RuntimeError("Auto-update is disabled (manifest URL not configured).")

    from updater import fetch_update_manifest

    return fetch_update_manifest(
        AUTO_UPDATE_MANIFEST_URL,
        requests_get=requests.get,
        app_id=APP_ID,
        check_timeout_sec=AUTO_UPDATE_CHECK_TIMEOUT_SEC,
        normalize_manifest=_normalize_update_manifest,
    )


def _set_auto_update_status(text):
    global auto_update_status
    auto_update_status = str(text or "").strip() or "Updater: idle."


def _load_update_runtime_state():
    from updater import load_update_runtime_state

    return load_update_runtime_state(
        UPDATE_STATE_FILE,
        now_ts=time.time(),
        stale_after_sec=(7 * 24 * 3600),
    )


def _save_update_runtime_state(state):
    from updater import save_update_runtime_state

    try:
        save_update_runtime_state(
            UPDATE_STATE_FILE,
            state,
            atomic_write_json_fn=atomic_write_json,
        )
    except Exception:
        pass


def _record_forced_update_attempt(version):
    from updater import record_forced_update_attempt

    state = _load_update_runtime_state()
    state = record_forced_update_attempt(
        state,
        version,
        now_ts=time.time(),
    )
    _save_update_runtime_state(state)


def _clear_forced_update_attempt(version):
    from updater import clear_forced_update_attempt

    state = _load_update_runtime_state()
    state = clear_forced_update_attempt(state, version)
    _save_update_runtime_state(state)


def _forced_update_backoff_info(version):
    from updater import forced_update_backoff_info

    state = _load_update_runtime_state()
    return forced_update_backoff_info(
        state,
        version,
        max_attempts=AUTO_UPDATE_FORCE_MAX_ATTEMPTS,
        cooldown_sec=AUTO_UPDATE_FORCE_RETRY_COOLDOWN_SEC,
        now_ts=time.time(),
    )


_AUTO_UPDATE_STATE_KEYS = {
    "auto_update_available",
    "auto_update_check_in_progress",
    "auto_update_download_bytes",
    "auto_update_download_in_progress",
    "auto_update_download_total_bytes",
    "auto_update_download_version",
    "auto_update_last_check_ts",
    "auto_update_last_error",
    "auto_update_last_notified_version",
    "auto_update_ready_path",
    "auto_update_ready_version",
    "auto_update_remote_manifest",
}


def _auto_update_state_get(key, default=None):
    normalized = str(key or "").strip()
    if normalized not in _AUTO_UPDATE_STATE_KEYS:
        return default
    return globals().get(normalized, default)


def _auto_update_state_set(key, value):
    normalized = str(key or "").strip()
    if normalized not in _AUTO_UPDATE_STATE_KEYS:
        return value
    globals()[normalized] = value
    return value


def _update_status_summary_text():
    from updater import update_status_summary_text

    state = {
        "auto_update_download_in_progress": bool(auto_update_download_in_progress),
        "auto_update_download_bytes": int(auto_update_download_bytes),
        "auto_update_download_total_bytes": int(auto_update_download_total_bytes),
        "auto_update_download_version": str(auto_update_download_version or ""),
        "auto_update_check_in_progress": bool(auto_update_check_in_progress),
        "auto_update_status": str(auto_update_status or ""),
    }
    return update_status_summary_text(
        state,
        auto_update_enabled=bool(AUTO_UPDATE_ENABLED),
        format_bytes_compact_fn=_format_bytes_compact,
    )


def _update_detail_summary_text():
    from updater import update_detail_summary_text

    state = {
        "auto_update_available": bool(auto_update_available),
        "auto_update_remote_manifest": dict(auto_update_remote_manifest)
        if isinstance(auto_update_remote_manifest, dict)
        else {},
        "auto_update_last_check_ts": float(auto_update_last_check_ts),
        "auto_update_last_error": str(auto_update_last_error or ""),
    }
    return update_detail_summary_text(
        state,
        auto_update_enabled=bool(AUTO_UPDATE_ENABLED),
        current_version=_current_app_version(),
        format_duration_compact_fn=_format_duration_compact,
        now_ts=time.time(),
    )


def _friendly_update_error_message(error):
    from updater import friendly_update_error_message

    return friendly_update_error_message(error)


def run_auto_update_flow(parent=None, startup=False):
    from updater import run_auto_update_flow_controller

    run_auto_update_flow_controller(
        parent=parent,
        startup=bool(startup),
        auto_update_enabled=bool(AUTO_UPDATE_ENABLED),
        state_get=_auto_update_state_get,
        set_status_fn=_set_auto_update_status,
        notify_fn=notify,
        check_for_updates_async_fn=check_for_updates_async,
        show_themed_info_fn=show_themed_info,
        download_and_install_update_async_fn=download_and_install_update_async,
        friendly_update_error_message_fn=_friendly_update_error_message,
        is_frozen=bool(getattr(sys, "frozen", False)),
    )


def check_for_updates_async(force=False, silent=False, on_complete=None):
    from updater import check_for_updates_async_controller

    check_for_updates_async_controller(
        force=bool(force),
        silent=bool(silent),
        on_complete=on_complete,
        auto_update_enabled=bool(AUTO_UPDATE_ENABLED),
        state_get=_auto_update_state_get,
        state_set=_auto_update_state_set,
        auto_update_min_check_interval_sec=int(AUTO_UPDATE_MIN_CHECK_INTERVAL_SEC),
        current_time_fn=time.time,
        current_app_version_fn=_current_app_version,
        fetch_manifest_fn=_fetch_update_manifest,
        compare_versions_fn=_compare_versions,
        staged_update_path_for_version_fn=_staged_update_path_for_version,
        compute_sha256_file_fn=_compute_sha256_file,
        set_status_fn=_set_auto_update_status,
        notify_fn=notify,
        clear_forced_update_attempt_fn=_clear_forced_update_attempt,
        run_async_task_fn=_run_async_task,
    )


def _download_update_binary(manifest):
    global auto_update_download_bytes, auto_update_download_total_bytes, auto_update_download_version
    from updater import download_update_binary

    def _on_progress(downloaded, total, version):
        global auto_update_download_bytes, auto_update_download_total_bytes, auto_update_download_version
        auto_update_download_bytes = max(0, int(downloaded))
        auto_update_download_total_bytes = max(0, int(total))
        auto_update_download_version = str(version or "latest").strip() or "latest"

    return download_update_binary(
        manifest,
        update_cache_dir=UPDATE_CACHE_DIR,
        app_id=APP_ID,
        check_timeout_sec=AUTO_UPDATE_CHECK_TIMEOUT_SEC,
        download_timeout_sec=AUTO_UPDATE_DOWNLOAD_TIMEOUT_SEC,
        max_file_bytes=AUTO_UPDATE_MAX_FILE_BYTES,
        chunk_bytes=AUTO_UPDATE_DOWNLOAD_CHUNK_BYTES,
        requests_get=requests.get,
        progress_callback=_on_progress,
        compute_sha256_file_fn=_compute_sha256_file,
        staged_update_path_resolver=_staged_update_path_for_version,
        format_bytes_compact_fn=_format_bytes_compact,
    )


def _launch_update_installer_and_exit(staged_exe_path):
    if os.name != "nt":
        raise RuntimeError("Auto-install is currently supported on Windows only.")
    if not getattr(sys, "frozen", False):
        raise RuntimeError("Auto-install requires the packaged EXE build.")

    source_exe = os.path.abspath(str(staged_exe_path or ""))
    if not source_exe or not os.path.exists(source_exe):
        raise RuntimeError("Downloaded update file is missing.")
    target_exe = os.path.abspath(str(sys.executable or ""))
    if not target_exe or not os.path.exists(target_exe):
        raise RuntimeError("Current executable path could not be resolved.")

    os.makedirs(UPDATE_CACHE_DIR, exist_ok=True)

    def _batch_safe(value):
        return str(value or "").replace("%", "%%")

    pid_value = int(os.getpid())
    script_path = os.path.join(
        UPDATE_CACHE_DIR,
        f"apply_update_{pid_value}_{int(time.time())}.bat",
    )
    log_path = os.path.join(
        UPDATE_CACHE_DIR,
        f"apply_update_{pid_value}.log",
    )

    lines = [
        "@echo off",
        "setlocal enableextensions",
        f"set \"NEW_EXE={_batch_safe(source_exe)}\"",
        f"set \"TARGET_EXE={_batch_safe(target_exe)}\"",
        f"set \"TARGET_BAK={_batch_safe(target_exe)}.bak\"",
        f"set \"UPDATE_LOG={_batch_safe(log_path)}\"",
        "echo [%date% %time%] updater-start > \"%UPDATE_LOG%\"",
        "timeout /t 1 /nobreak >nul",
        "if not exist \"%NEW_EXE%\" (",
        "  echo [%date% %time%] missing-new-exe >> \"%UPDATE_LOG%\"",
        "  goto FAIL",
        ")",
        "echo [%date% %time%] apply-start >> \"%UPDATE_LOG%\"",
        "for /L %%R in (1,1,240) do (",
        "  if exist \"%TARGET_BAK%\" del /f /q \"%TARGET_BAK%\" >nul 2>&1",
        "  if exist \"%TARGET_EXE%\" (",
        "    move /y \"%TARGET_EXE%\" \"%TARGET_BAK%\" >nul 2>&1",
        "    if errorlevel 1 (",
        "      timeout /t 1 /nobreak >nul",
        "    ) else (",
        "      move /y \"%NEW_EXE%\" \"%TARGET_EXE%\" >nul 2>&1",
        "      if errorlevel 1 (",
        "        if exist \"%TARGET_BAK%\" move /y \"%TARGET_BAK%\" \"%TARGET_EXE%\" >nul 2>&1",
        "        timeout /t 1 /nobreak >nul",
        "      ) else (",
        "        goto COMPLETE",
        "      )",
        "    )",
        "  ) else (",
        "    move /y \"%NEW_EXE%\" \"%TARGET_EXE%\" >nul 2>&1",
        "    if not errorlevel 1 goto COMPLETE",
        "    timeout /t 1 /nobreak >nul",
        "  )",
        ")",
        "goto FAIL",
        ":COMPLETE",
        "if not exist \"%TARGET_EXE%\" goto FAIL",
        "echo [%date% %time%] apply-complete >> \"%UPDATE_LOG%\"",
        "if exist \"%TARGET_BAK%\" del /f /q \"%TARGET_BAK%\" >nul 2>&1",
        "del /f /q \"%~f0\" >nul 2>&1",
        "exit /b 0",
        ":FAIL",
        "echo [%date% %time%] apply-failed-rollback >> \"%UPDATE_LOG%\"",
        "if exist \"%TARGET_BAK%\" move /y \"%TARGET_BAK%\" \"%TARGET_EXE%\" >nul 2>&1",
        "echo [%date% %time%] rollback-complete >> \"%UPDATE_LOG%\"",
        "rem Keep updater script + log for debugging when replacement fails.",
        "exit /b 1",
    ]
    with open(script_path, "w", encoding="utf-8", newline="\r\n") as handle:
        handle.write("\r\n".join(lines) + "\r\n")

    creation_flags = (
        int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        | int(getattr(subprocess, "DETACHED_PROCESS", 0))
        | int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    )
    startup_info = None
    try:
        startup_info = subprocess.STARTUPINFO()
        startup_info.dwFlags |= int(getattr(subprocess, "STARTF_USESHOWWINDOW", 0))
        startup_info.wShowWindow = int(getattr(subprocess, "SW_HIDE", 0))
    except Exception:
        startup_info = None
    subprocess.Popen(
        ["cmd", "/c", script_path],
        close_fds=True,
        creationflags=creation_flags,
        startupinfo=startup_info,
    )

    try:
        save_game()
    except Exception:
        pass
    try:
        root.destroy()
    except Exception:
        pass
    # Ensure the old EXE process exits quickly so replacement is not blocked.
    os._exit(0)


def install_ready_update(parent=None, skip_confirm=False, silent=False):
    if not auto_update_ready_path or not os.path.exists(auto_update_ready_path):
        if not silent:
            notify("No verified update package is ready to install.")
        return False
    manifest = dict(auto_update_remote_manifest) if isinstance(auto_update_remote_manifest, dict) else {}
    if _is_manifest_payload_same_as_running_binary(manifest):
        if not silent:
            notify(
                "Downloaded package is identical to your current EXE. "
                "Upload a newly built EXE (with bumped build_info version) first."
            )
        _set_auto_update_status("Update package equals current EXE; install skipped.")
        return False
    if (not skip_confirm):
        version_hint = str(auto_update_ready_version or "new version").strip()
        try:
            proceed = ask_themed_yes_no(
                "Install Update",
                f"Install v{version_hint} now?\n\nThe game will restart automatically.",
                parent=parent,
                yes_text="Install & Restart",
                no_text="Later",
                icon="⬆️",
                accent="#2563eb",
            )
        except Exception:
            proceed = False
        if not proceed:
            return False

    try:
        version_hint = str(auto_update_ready_version or "new version").strip()
        _set_auto_update_status(f"Update {version_hint} is ready. Closing game to install...")
        _launch_update_installer_and_exit(auto_update_ready_path)
        return True
    except Exception as exc:
        friendly = _friendly_update_error_message(exc)
        if not silent:
            notify(f"Update install failed: {friendly}")
        _set_auto_update_status(f"Update install failed: {friendly}")
        return False


def download_and_install_update_async(parent=None, force_no_prompt=False, silent=False, startup_forced=False):
    from updater import download_and_install_update_async_controller

    download_and_install_update_async_controller(
        parent=parent,
        force_no_prompt=bool(force_no_prompt),
        silent=bool(silent),
        startup_forced=bool(startup_forced),
        auto_update_enabled=bool(AUTO_UPDATE_ENABLED),
        is_frozen=bool(getattr(sys, "frozen", False)),
        state_get=_auto_update_state_get,
        state_set=_auto_update_state_set,
        set_status_fn=_set_auto_update_status,
        notify_fn=notify,
        ask_yes_no_fn=ask_themed_yes_no,
        install_ready_update_fn=install_ready_update,
        check_for_updates_async_fn=check_for_updates_async,
        record_forced_update_attempt_fn=_record_forced_update_attempt,
        download_update_binary_fn=_download_update_binary,
        is_manifest_payload_same_as_running_binary_fn=_is_manifest_payload_same_as_running_binary,
        current_app_version_fn=_current_app_version,
        run_async_task_fn=_run_async_task,
        friendly_update_error_message_fn=_friendly_update_error_message,
    )


def open_update_releases_page():
    target_url = str(AUTO_UPDATE_RELEASES_URL or "").strip()
    if not target_url:
        target_url = str(AUTO_UPDATE_MANIFEST_URL or "").strip()
    if not target_url:
        notify("No update URL is configured.")
        return
    try:
        webbrowser.open(target_url, new=2)
    except Exception as exc:
        notify(f"Could not open update page: {exc}")


def schedule_auto_update_check(delay_ms=None):
    global auto_update_poll_job
    if not AUTO_UPDATE_ENABLED:
        return
    safe_delay = AUTO_UPDATE_STARTUP_DELAY_MS if delay_ms is None else max(250, int(delay_ms))
    if auto_update_poll_job is not None:
        try:
            root.after_cancel(auto_update_poll_job)
        except Exception:
            pass
        auto_update_poll_job = None

    def _normal_interval_ms():
        interval_sec = max(
            int(AUTO_UPDATE_MIN_CHECK_INTERVAL_SEC),
            int(AUTO_UPDATE_IN_GAME_CHECK_INTERVAL_SEC),
        )
        return max(60_000, int(interval_sec * 1000))

    def _rate_limit_interval_ms():
        interval_sec = max(
            int(AUTO_UPDATE_MIN_CHECK_INTERVAL_SEC),
            int(AUTO_UPDATE_IN_GAME_CHECK_INTERVAL_SEC),
            int(AUTO_UPDATE_RATE_LIMIT_BACKOFF_SEC),
        )
        return max(60_000, int(interval_sec * 1000))

    def _schedule_next(delay_value_ms):
        global auto_update_poll_job
        try:
            auto_update_poll_job = root.after(max(60_000, int(delay_value_ms)), run_check)
        except Exception:
            auto_update_poll_job = None

    def _is_rate_limit_error(reason_text):
        reason = str(reason_text or "").strip().lower()
        if not reason:
            return False
        if "rate limit" in reason or "too many requests" in reason:
            return True
        if "manifest request failed" in reason and ("429" in reason or "403" in reason):
            return True
        if "http 429" in reason or "status code 429" in reason:
            return True
        return False

    def run_check():
        global auto_update_poll_job
        auto_update_poll_job = None
        if not AUTO_UPDATE_ENABLED:
            return
        if bool(auto_update_download_in_progress):
            _schedule_next(_normal_interval_ms())
            return
        if bool(auto_update_check_in_progress):
            _schedule_next(60_000)
            return

        def _after_check(result):
            if isinstance(result, dict) and bool(result.get("ok", False)):
                _schedule_next(_normal_interval_ms())
                return
            reason = ""
            if isinstance(result, dict):
                reason = str(result.get("reason", "")).strip()
            if not reason:
                reason = str(auto_update_last_error or "").strip()
            if _is_rate_limit_error(reason):
                _schedule_next(_rate_limit_interval_ms())
            else:
                _schedule_next(_normal_interval_ms())

        check_for_updates_async(force=False, silent=True, on_complete=_after_check)

    try:
        auto_update_poll_job = root.after(safe_delay, run_check)
    except Exception:
        auto_update_poll_job = None


def run_mandatory_startup_update_check():
    global auto_update_startup_enforce_ran
    if auto_update_startup_enforce_ran:
        return
    auto_update_startup_enforce_ran = True

    if not AUTO_UPDATE_ENABLED:
        return
    run_auto_update_flow(parent=None, startup=True)


def _reset_playfab_session():
    global playfab_session_ticket, playfab_player_id
    playfab_session_ticket = None
    playfab_player_id = None


def _is_valid_playfab_custom_id(value):
    candidate = str(value or "").strip()
    if len(candidate) < 12 or len(candidate) > 128:
        return False
    for ch in candidate:
        if ch.isalnum():
            continue
        if ch in ("-", "_", ".", ":"):
            continue
        return False
    return True


def _read_playfab_identity_file():
    if not os.path.exists(PLAYFAB_IDENTITY_FILE):
        return ""
    try:
        with open(PLAYFAB_IDENTITY_FILE, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if isinstance(payload, dict):
            custom_id = str(payload.get("custom_id", "")).strip()
        else:
            custom_id = ""
    except Exception:
        return ""
    return custom_id if _is_valid_playfab_custom_id(custom_id) else ""


def _write_playfab_identity_file(custom_id):
    if not _is_valid_playfab_custom_id(custom_id):
        return False
    payload = {
        "custom_id": str(custom_id),
        "created_at": int(time.time()),
    }
    try:
        _atomic_write_json(PLAYFAB_IDENTITY_FILE, payload)
        return True
    except Exception:
        return False


def _ensure_playfab_custom_id():
    global playfab_custom_id
    # Device-local identity prevents multiple PCs from accidentally sharing one PlayFab account.
    disk_id = _read_playfab_identity_file()
    if disk_id:
        playfab_custom_id = disk_id
        return disk_id

    # Fallback: if save data already has a valid id, keep using it and persist to identity file.
    in_memory_id = str(playfab_custom_id or "").strip()
    if _is_valid_playfab_custom_id(in_memory_id):
        playfab_custom_id = in_memory_id
        _write_playfab_identity_file(in_memory_id)
        return in_memory_id

    generated = f"cookieclicker-{uuid.uuid4().hex}"
    playfab_custom_id = generated
    _write_playfab_identity_file(generated)
    return generated


def _sanitize_playfab_display_name(value):
    cleaned = str(value or "").strip()
    if not cleaned:
        return ""
    cleaned = "".join(ch for ch in cleaned if ch.isprintable())
    cleaned = cleaned[:25].strip()
    if len(cleaned) < 3:
        return ""
    return cleaned


def set_playfab_config(title_id=None, statistic_name=None, leaderboard_name=None, display_name=None):
    global playfab_title_id, playfab_stat_name, playfab_leaderboard_name, playfab_display_name
    session_reset_required = False
    changed = False

    if playfab_title_id != PLAYFAB_FIXED_TITLE_ID:
        playfab_title_id = PLAYFAB_FIXED_TITLE_ID
        session_reset_required = True
        changed = True
    if playfab_stat_name != PLAYFAB_FIXED_STAT_NAME:
        playfab_stat_name = PLAYFAB_FIXED_STAT_NAME
        changed = True
    if playfab_leaderboard_name != PLAYFAB_FIXED_LEADERBOARD_NAME:
        playfab_leaderboard_name = PLAYFAB_FIXED_LEADERBOARD_NAME
        changed = True

    if display_name is not None:
        cleaned_name = _sanitize_playfab_display_name(display_name)
        if cleaned_name != playfab_display_name:
            playfab_display_name = cleaned_name
            changed = True

    if session_reset_required:
        _reset_playfab_session()
    _ensure_playfab_custom_id()
    if changed:
        schedule_save(500)


def _update_playfab_cached_display_name(display_name):
    global playfab_cached_leaderboard_entries, playfab_cached_around_entries, playfab_cached_me_entry
    clean_name = _sanitize_playfab_display_name(display_name)
    player_id = str(playfab_player_id or "").strip()
    if not clean_name or not player_id:
        return

    for bucket in (playfab_cached_leaderboard_entries, playfab_cached_around_entries):
        if not isinstance(bucket, list):
            continue
        for entry in bucket:
            if not isinstance(entry, dict):
                continue
            if str(entry.get("PlayFabId") or "").strip() == player_id:
                entry["DisplayName"] = clean_name

    if isinstance(playfab_cached_me_entry, dict):
        if str(playfab_cached_me_entry.get("PlayFabId") or "").strip() == player_id:
            playfab_cached_me_entry["DisplayName"] = clean_name


def _playfab_base_url():
    title = str(playfab_title_id or "").strip().upper()
    if not title:
        return ""
    return f"https://{title}.playfabapi.com"


def _playfab_error_text(raw_response, fallback="Online request failed."):
    if not isinstance(raw_response, dict):
        return fallback
    error_name = str(raw_response.get("error", "")).strip()
    error_message = raw_response.get("errorMessage", "")
    error_details = raw_response.get("errorDetails", {})

    detail_text = ""
    if isinstance(error_details, dict) and error_details:
        chunks = []
        for key, values in error_details.items():
            if isinstance(values, (list, tuple)):
                value_text = ", ".join(str(v) for v in values)
            else:
                value_text = str(values)
            chunks.append(f"{key}: {value_text}")
        detail_text = "; ".join(chunks)

    primary = str(error_message).strip()
    if detail_text:
        primary = f"{primary} ({detail_text})" if primary else detail_text
    if not primary:
        primary = fallback
    if error_name and error_name not in primary:
        return f"{error_name}: {primary}"
    return primary


def _format_playfab_exception(exc):
    text = str(exc).strip() or "Unknown online error."
    if "APINotEnabledForGameClientAccess" in text:
        return "Online service is temporarily unavailable."
    if "PlayerCreationDisabled" in text:
        return "Online account creation is disabled for this build."
    if "NameNotAvailable" in text or "name not available" in text.lower():
        return "That display name is already taken."
    if "FunctionNotFound" in text or "CloudScript function name is missing" in text:
        return "Online event service is temporarily unavailable."
    if "first-billion state" in text.lower():
        return "Online event state could not be loaded."
    return text


def _playfab_post(path, payload, session_ticket=None):
    base_url = _playfab_base_url()
    if not base_url:
        raise RuntimeError("Online service ID is not configured.")
    url = f"{base_url}{path}"
    headers = {"Content-Type": "application/json"}
    if session_ticket:
        headers["X-Authorization"] = session_ticket

    try:
        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=PLAYFAB_REQUEST_TIMEOUT_SEC,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not reach online service ({exc})") from exc

    try:
        body = response.json()
    except Exception:
        body = {}

    if response.status_code != 200:
        error_text = _playfab_error_text(body, fallback=f"HTTP {response.status_code}")
        raise RuntimeError(error_text)

    if isinstance(body, dict) and body.get("errorCode"):
        error_text = _playfab_error_text(body)
        raise RuntimeError(error_text)

    if not isinstance(body, dict):
        raise RuntimeError("Unexpected online-service response.")
    return body.get("data", {})


def _sanitize_playfab_stat_name(raw_name, fallback_name):
    candidate = str(raw_name or "").strip()
    if not candidate:
        candidate = str(fallback_name or "").strip()
    cleaned = "".join(ch for ch in candidate if ch.isalnum() or ch == "_")
    if cleaned:
        return cleaned[:128]
    fallback = "".join(ch for ch in str(fallback_name or "StatValue") if ch.isalnum() or ch == "_")
    return (fallback or "StatValue")[:128]


def _clamp_playfab_stat_value(raw_value, minimum=0, maximum=PLAYFAB_STAT_INT_MAX):
    try:
        value = int(round(float(raw_value)))
    except Exception:
        value = int(minimum)
    if value < int(minimum):
        value = int(minimum)
    if value > int(maximum):
        value = int(maximum)
    return int(value)


def _non_negative_int(raw_value, default=0):
    try:
        value = int(round(float(raw_value)))
    except Exception:
        value = int(default)
    return max(0, int(value))


def _split_playfab_score_value(raw_score):
    score_value = _non_negative_int(raw_score, default=0)
    base = int(PLAYFAB_SCORE_SPLIT_BASE)
    hi_value = score_value // base
    lo_value = score_value % base
    hi_clamped = _clamp_playfab_stat_value(hi_value, minimum=0, maximum=PLAYFAB_STAT_INT_MAX)
    lo_clamped = _clamp_playfab_stat_value(lo_value, minimum=0, maximum=PLAYFAB_STAT_INT_MAX)
    overflowed = hi_value > int(PLAYFAB_STAT_INT_MAX)
    if overflowed:
        lo_clamped = int(PLAYFAB_STAT_INT_MAX)
    return {
        "score": int(score_value),
        "score_hi": int(hi_clamped),
        "score_lo": int(lo_clamped),
        "overflowed": bool(overflowed),
    }


def _resolve_playfab_entry_score(entry, score_hi_map=None, score_lo_map=None):
    if not isinstance(entry, dict):
        return 0
    base_score = _non_negative_int(entry.get("StatValue", 0), default=0)
    player_id = str(entry.get("PlayFabId") or "").strip()
    if not player_id:
        return int(base_score)
    hi_map = score_hi_map if isinstance(score_hi_map, dict) else {}
    lo_map = score_lo_map if isinstance(score_lo_map, dict) else {}
    has_hi = player_id in hi_map
    has_lo = player_id in lo_map
    if not has_hi and not has_lo:
        return int(base_score)
    hi_value = _non_negative_int(hi_map.get(player_id, 0), default=0) if has_hi else None
    lo_value = (
        _clamp_playfab_stat_value(lo_map.get(player_id, 0), minimum=0, maximum=PLAYFAB_STAT_INT_MAX)
        if has_lo
        else None
    )
    if hi_value is None and lo_value is not None:
        return max(int(base_score), int(lo_value))
    if hi_value is not None and lo_value is None:
        return max(int(base_score), int(hi_value) * int(PLAYFAB_SCORE_SPLIT_BASE))
    assert hi_value is not None and lo_value is not None
    full_score = int(hi_value) * int(PLAYFAB_SCORE_SPLIT_BASE) + int(lo_value)
    return max(int(base_score), int(full_score))


def _build_playfab_statistics_payload(
    score_raw,
    cps_raw,
    level_raw,
    prestige_raw,
    updated_raw,
    goal_progress_raw=0,
    goal_reached_ts_raw=0,
    achievements_raw=0,
    playtime_raw=0,
):
    split_score = _split_playfab_score_value(score_raw)
    # Keep payload builder resilient in stripped-down test harnesses where
    # new optional stat-name globals may not be injected.
    achievements_stat_name = globals().get(
        "playfab_achievements_stat_name",
        "AchievementsCount",
    )
    playtime_stat_name = globals().get(
        "playfab_playtime_stat_name",
        "TotalPlaytimeSec",
    )
    goal_progress_stat_name = globals().get(
        "playfab_goal_progress_stat_name",
        "PrestigeMarathonResets",
    )
    goal_reached_ts_stat_name = globals().get(
        "playfab_goal_reached_ts_stat_name",
        "PrestigeMarathonReachedTs",
    )
    specs = [
        ("score", playfab_stat_name, "HighScore", split_score["score"]),
        ("score_hi", playfab_score_hi_stat_name, "HighScoreHi", split_score["score_hi"]),
        ("score_lo", playfab_score_lo_stat_name, "HighScoreLo", split_score["score_lo"]),
        ("cps", playfab_cps_stat_name, "CurrentCPS", cps_raw),
        ("level", playfab_level_stat_name, "PlayerLevel", level_raw),
        ("prestige", playfab_prestige_stat_name, "PrestigeResets", prestige_raw),
        ("achievements", achievements_stat_name, "AchievementsCount", achievements_raw),
        ("playtime", playtime_stat_name, "TotalPlaytimeSec", playtime_raw),
        ("goal_progress", goal_progress_stat_name, "PrestigeMarathonResets", goal_progress_raw),
        ("goal_reached_ts", goal_reached_ts_stat_name, "PrestigeMarathonReachedTs", goal_reached_ts_raw),
        ("updated", playfab_updated_stat_name, "LastUpdatedTs", updated_raw),
    ]
    stats = []
    values_by_key = {}
    seen_names = set()
    for key, raw_name, fallback_name, raw_value in specs:
        stat_name = _sanitize_playfab_stat_name(raw_name, fallback_name)
        if not stat_name or stat_name in seen_names:
            continue
        seen_names.add(stat_name)
        clamped_value = _clamp_playfab_stat_value(raw_value, minimum=0, maximum=PLAYFAB_STAT_INT_MAX)
        stats.append({"StatisticName": stat_name, "Value": clamped_value})
        values_by_key[key] = clamped_value
    return {
        "statistics": stats,
        "values": values_by_key,
        "score_capped": bool(split_score["score"] > int(PLAYFAB_STAT_INT_MAX)),
        "score_split_overflow": bool(split_score["overflowed"]),
    }


def _empty_first_billion_state():
    return {
        "achieved": False,
        "player_id": "",
        "display_name": "",
        "score": 0,
        "updated_ts": 0,
    }


def _normalize_first_billion_state_payload(raw_state):
    if not isinstance(raw_state, dict):
        return None
    winner_block = raw_state.get("winner") if isinstance(raw_state.get("winner"), dict) else {}
    player_id = str(
        raw_state.get("player_id")
        or raw_state.get("winner_player_id")
        or raw_state.get("PlayFabId")
        or winner_block.get("player_id")
        or winner_block.get("PlayFabId")
        or ""
    ).strip()
    display_name = str(
        raw_state.get("display_name")
        or raw_state.get("winner_name")
        or winner_block.get("display_name")
        or winner_block.get("name")
        or ""
    ).strip()
    has_state_keys = any(
        key in raw_state
        for key in (
            "achieved",
            "player_id",
            "winner_player_id",
            "display_name",
            "winner_name",
            "score",
            "updated_ts",
            "winner",
            "event_completed",
        )
    )
    if not has_state_keys and not player_id:
        return None
    achieved = bool(
        raw_state.get("achieved", raw_state.get("event_completed", bool(player_id)))
    ) and bool(player_id)
    try:
        score = int(
            raw_state.get(
                "score",
                raw_state.get(
                    "winner_score",
                    winner_block.get("score", PLAYFAB_FIRST_BILLION_TARGET if achieved else 0),
                ),
            )
        )
    except Exception:
        score = PLAYFAB_FIRST_BILLION_TARGET if achieved else 0
    try:
        updated_ts = int(
            raw_state.get(
                "updated_ts",
                raw_state.get("winner_updated_ts", winner_block.get("updated_ts", 0)),
            )
        )
    except Exception:
        updated_ts = 0
    if achieved:
        score = max(int(PLAYFAB_FIRST_BILLION_TARGET), score)
    return {
        "achieved": bool(achieved),
        "player_id": player_id if achieved else "",
        "display_name": (display_name if achieved else ""),
        "score": max(0, int(score)),
        "updated_ts": max(0, int(updated_ts)),
    }


def _extract_first_billion_state_from_result(function_result):
    candidates = []
    if isinstance(function_result, dict):
        candidates.extend(
            [
                function_result.get("state"),
                function_result.get("first_billion_state"),
                function_result.get("first_billion"),
                function_result.get("winner"),
                function_result.get("result"),
                function_result.get("data"),
                function_result,
            ]
        )
    else:
        candidates.append(function_result)
    for candidate in candidates:
        normalized = _normalize_first_billion_state_payload(candidate)
        if normalized is not None:
            return normalized
    return None


def _compact_entries_for_goal_cloudscript(
    entries,
    updated_map,
    score_hi_map=None,
    score_lo_map=None,
    limit=40,
):
    ranked = []
    if isinstance(entries, list):
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            player_id = str(entry.get("PlayFabId") or "").strip()
            if not player_id:
                continue
            score = _resolve_playfab_entry_score(
                entry,
                score_hi_map=score_hi_map,
                score_lo_map=score_lo_map,
            )
            try:
                updated_ts = max(0, int(updated_map.get(player_id, 0)))
            except Exception:
                updated_ts = 0
            ranked.append(
                {
                    "player_id": player_id,
                    "display_name": _playfab_entry_display_name(entry),
                    "score": score,
                    "updated_ts": updated_ts,
                    "position": max(0, int(entry.get("Position", 0))),
                }
            )
    ranked.sort(key=lambda row: (-int(row["score"]), int(row["position"]), row["player_id"]))
    deduped = []
    seen = set()
    for row in ranked:
        player_id = str(row.get("player_id", "")).strip()
        if not player_id or player_id in seen:
            continue
        seen.add(player_id)
        deduped.append(row)
        if len(deduped) >= int(max(1, limit)):
            break
    return deduped


def _playfab_execute_cloudscript(function_name, function_parameter=None, generate_playstream_event=False):
    clean_name = str(function_name or "").strip()
    if not clean_name:
        raise RuntimeError("CloudScript function name is missing.")
    playfab_login(force=False)
    response = _playfab_post(
        "/Client/ExecuteCloudScript",
        {
            "FunctionName": clean_name,
            "FunctionParameter": function_parameter if isinstance(function_parameter, dict) else {},
            "GeneratePlayStreamEvent": bool(generate_playstream_event),
        },
        session_ticket=playfab_session_ticket,
    )
    error_name = str(response.get("Error") or "").strip()
    if error_name:
        error_message = str(response.get("ErrorMessage") or "CloudScript execution failed.").strip()
        raise RuntimeError(f"{error_name}: {error_message}")
    if bool(response.get("FunctionResultTooLarge", False)):
        raise RuntimeError("CloudScript returned a payload that is too large.")
    return response


def _resolve_first_billion_state(
    entries,
    updated_map,
    fallback_state,
    score_hi_map=None,
    score_lo_map=None,
    goal_progress_map=None,
    goal_reached_ts_map=None,
):
    fallback = dict(fallback_state) if isinstance(fallback_state, dict) else _empty_first_billion_state()
    cloud_fn = str(PLAYFAB_GOAL_CLOUDSCRIPT_FUNCTION or "").strip()
    if not cloud_fn:
        if PLAYFAB_GOAL_REQUIRE_AUTHORITATIVE:
            raise RuntimeError("Authoritative community-goal lock requires PLAYFAB_GOAL_CLOUDSCRIPT_FUNCTION.")
        return {
            "state": fallback,
            "source": "local",
            "error": "",
        }

    cloud_payload = {
        "event_id": "first_to_1b_cookies",
        "target": int(PLAYFAB_FIRST_BILLION_TARGET),
        "title": PLAYFAB_FIRST_BILLION_TITLE,
        "leaderboard_name": str(playfab_leaderboard_name or PLAYFAB_FIXED_LEADERBOARD_NAME),
        "score_stat_name": _sanitize_playfab_stat_name(playfab_stat_name, "HighScore"),
        "top_entries": _compact_entries_for_goal_cloudscript(
            entries,
            updated_map,
            score_hi_map=score_hi_map,
            score_lo_map=score_lo_map,
            limit=40,
        ),
        "previous_state": fallback,
        "local_player_id": str(playfab_player_id or "").strip(),
        "local_score": int(max(0, round(float(economy_state.cookies)))),
    }
    if PLAYFAB_GOAL_ADMIN_TOKEN:
        cloud_payload["admin_token"] = str(PLAYFAB_GOAL_ADMIN_TOKEN)

    try:
        cloud_response = _playfab_execute_cloudscript(
            cloud_fn,
            function_parameter=cloud_payload,
            generate_playstream_event=False,
        )
        function_result = cloud_response.get("FunctionResult")
        normalized = _extract_first_billion_state_from_result(function_result)
        if normalized is None:
            raise RuntimeError("CloudScript returned no valid first-billion state.")
        return {
            "state": normalized,
            "source": "authoritative",
            "error": "",
        }
    except Exception as exc:
        message = _format_playfab_exception(exc)
        if PLAYFAB_GOAL_REQUIRE_AUTHORITATIVE:
            raise RuntimeError(message)
        return {
            "state": fallback,
            "source": "local-fallback",
            "error": message,
        }


def playfab_goal_admin_set_winner(player_id, display_name="", score=None):
    clean_player_id = str(player_id or "").strip()
    if not clean_player_id:
        raise RuntimeError("Missing winner player ID.")
    function_name = str(PLAYFAB_GOAL_ADMIN_FUNCTION or "").strip()
    if not function_name:
        raise RuntimeError("PLAYFAB_GOAL_ADMIN_FUNCTION is not configured.")
    payload = {
        "action": "set_winner",
        "event_id": "first_to_1b_cookies",
        "target": int(PLAYFAB_FIRST_BILLION_TARGET),
        "title": PLAYFAB_FIRST_BILLION_TITLE,
        "score_stat_name": _sanitize_playfab_stat_name(playfab_stat_name, "HighScore"),
        "winner_player_id": clean_player_id,
        "winner_display_name": str(display_name or "").strip(),
    }
    if score is not None:
        payload["winner_score"] = _clamp_playfab_stat_value(score, minimum=0, maximum=PLAYFAB_STAT_INT_MAX)
    if PLAYFAB_GOAL_ADMIN_TOKEN:
        payload["admin_token"] = str(PLAYFAB_GOAL_ADMIN_TOKEN)
    response = _playfab_execute_cloudscript(
        function_name,
        function_parameter=payload,
        generate_playstream_event=True,
    )
    function_result = response.get("FunctionResult")
    normalized = _extract_first_billion_state_from_result(function_result)
    if normalized is None or not bool(normalized.get("achieved", False)):
        raise RuntimeError("Admin override succeeded but no winner state was returned.")
    return normalized


def playfab_goal_admin_reset():
    function_name = str(PLAYFAB_GOAL_ADMIN_FUNCTION or "").strip()
    if not function_name:
        raise RuntimeError("PLAYFAB_GOAL_ADMIN_FUNCTION is not configured.")
    payload = {
        "action": "reset",
        "event_id": "first_to_1b_cookies",
        "target": int(PLAYFAB_FIRST_BILLION_TARGET),
        "title": PLAYFAB_FIRST_BILLION_TITLE,
        "score_stat_name": _sanitize_playfab_stat_name(playfab_stat_name, "HighScore"),
    }
    if PLAYFAB_GOAL_ADMIN_TOKEN:
        payload["admin_token"] = str(PLAYFAB_GOAL_ADMIN_TOKEN)
    response = _playfab_execute_cloudscript(
        function_name,
        function_parameter=payload,
        generate_playstream_event=True,
    )
    function_result = response.get("FunctionResult")
    normalized = _extract_first_billion_state_from_result(function_result)
    if normalized is None:
        return _empty_first_billion_state()
    return normalized


def playfab_login(force=False):
    global playfab_session_ticket, playfab_player_id
    if not force and playfab_session_ticket and playfab_player_id:
        return {
            "PlayFabId": playfab_player_id,
            "SessionTicket": playfab_session_ticket,
        }

    if not str(playfab_title_id or "").strip():
        raise RuntimeError("Online service is not configured for this build.")

    custom_id = _ensure_playfab_custom_id()
    login_data = _playfab_post(
        "/Client/LoginWithCustomID",
        {
            "TitleId": str(playfab_title_id).strip().upper(),
            "CustomId": custom_id,
            "CreateAccount": True,
        },
    )
    ticket = str(login_data.get("SessionTicket") or "").strip()
    player_id = str(login_data.get("PlayFabId") or "").strip()
    if not ticket or not player_id:
        raise RuntimeError("Online sign-in succeeded but returned invalid session data.")

    playfab_session_ticket = ticket
    playfab_player_id = player_id

    desired_name = _sanitize_playfab_display_name(playfab_display_name)
    if desired_name:
        try:
            _playfab_post(
                "/Client/UpdateUserTitleDisplayName",
                {"DisplayName": desired_name},
                session_ticket=ticket,
            )
        except Exception:
            # Name update can fail (e.g., already used); login should still succeed.
            pass

    return login_data


def playfab_update_display_name(new_display_name):
    global playfab_display_name
    cleaned_name = _sanitize_playfab_display_name(new_display_name)
    if not cleaned_name:
        raise RuntimeError("Display name must be 3-25 visible characters.")
    playfab_login(force=False)
    try:
        _playfab_post(
            "/Client/UpdateUserTitleDisplayName",
            {"DisplayName": cleaned_name},
            session_ticket=playfab_session_ticket,
        )
        playfab_display_name = cleaned_name
        return cleaned_name
    except Exception as exc:
        message = _format_playfab_exception(exc)
        lower_msg = str(message).lower()
        is_name_taken = ("namenotavailable" in lower_msg) or ("name not available" in lower_msg) or ("already reserved" in lower_msg)
        if not is_name_taken:
            raise

        # Edge case: server may report name conflict although current account already owns it.
        try:
            account_data = _playfab_post(
                "/Client/GetAccountInfo",
                {},
                session_ticket=playfab_session_ticket,
            )
            account_info = account_data.get("AccountInfo", {}) if isinstance(account_data, dict) else {}
            title_info = account_info.get("TitleInfo", {}) if isinstance(account_info, dict) else {}
            current_server_name = _sanitize_playfab_display_name(title_info.get("DisplayName", ""))
        except Exception:
            current_server_name = ""

        if current_server_name and current_server_name.lower() == cleaned_name.lower():
            playfab_display_name = current_server_name
            return current_server_name

        raise RuntimeError(
            "That display name is already taken. "
            "Try a different name."
        ) from exc


def _cloud_save_hash(save_payload):
    try:
        blob = json.dumps(save_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except Exception:
        blob = json.dumps({"fallback": str(time.time())}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()


def _decode_playfab_cloud_blob(raw_blob):
    try:
        parsed = json.loads(str(raw_blob))
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None

    # Preferred cloud shape.
    if isinstance(parsed.get("save"), dict):
        save_payload = parsed.get("save", {})
        try:
            saved_ts = float(parsed.get("saved_at", save_payload.get("last_saved_ts", 0.0)))
        except Exception:
            saved_ts = 0.0
        return {"save": save_payload, "saved_at": max(0.0, saved_ts)}

    # Backward compatibility: direct save payload.
    if "save_version" in parsed and "economy_state" in parsed:
        try:
            saved_ts = float(parsed.get("last_saved_ts", 0.0))
        except Exception:
            saved_ts = 0.0
        return {"save": parsed, "saved_at": max(0.0, saved_ts)}
    return None


def playfab_get_cloud_save():
    playfab_login(force=False)
    data = _playfab_post(
        "/Client/GetUserData",
        {"Keys": list(dict.fromkeys(PLAYFAB_CLOUD_SAVE_KEYS))},
        session_ticket=playfab_session_ticket,
    )
    user_data = data.get("Data", {})
    if not isinstance(user_data, dict):
        return {"found": False}

    decoded = None
    for key in dict.fromkeys(PLAYFAB_CLOUD_SAVE_KEYS):
        entry = user_data.get(key, {})
        if not isinstance(entry, dict):
            continue
        raw_value = entry.get("Value")
        if not raw_value:
            continue
        candidate = _decode_playfab_cloud_blob(raw_value)
        if not candidate or not isinstance(candidate.get("save"), dict):
            continue
        if decoded is None:
            decoded = candidate
            continue
        if float(candidate.get("saved_at", 0.0)) > float(decoded.get("saved_at", 0.0)):
            decoded = candidate

    if decoded is None:
        return {"found": False}
    return {
        "found": True,
        "save": decoded.get("save", {}),
        "saved_at": float(decoded.get("saved_at", 0.0)),
    }


def playfab_push_cloud_save(force=False, save_payload=None):
    playfab_login(force=False)
    payload = save_payload if isinstance(save_payload, dict) else _build_save_payload(
        timestamp=playfab_local_last_saved_ts if playfab_local_last_saved_ts > 0 else None
    )
    if not isinstance(payload, dict):
        payload = _build_save_payload()
    try:
        payload_saved_at = float(payload.get("last_saved_ts", 0.0))
    except Exception:
        payload_saved_at = 0.0
    if payload_saved_at <= 0.0:
        payload_saved_at = time.time()
        payload = dict(payload)
        payload["last_saved_ts"] = payload_saved_at
    payload_hash = _cloud_save_hash(payload)
    now_ts = time.time()

    if not force:
        if payload_hash == str(playfab_cloud_last_uploaded_hash or ""):
            if (now_ts - float(playfab_cloud_last_uploaded_ts or 0.0)) < PLAYFAB_CLOUD_MIN_UPLOAD_INTERVAL_SEC:
                return {
                    "uploaded": False,
                    "reason": "unchanged",
                    "saved_at": payload_saved_at,
                    "hash": payload_hash,
                }

    cloud_blob = json.dumps(
        {
            "schema": "cookie_clicker_cloud_v1",
            "saved_at": payload_saved_at,
            "save": payload,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    _playfab_post(
        "/Client/UpdateUserData",
        {
            "Data": {PLAYFAB_CLOUD_SAVE_KEY: cloud_blob},
            "Permission": "Private",
        },
        session_ticket=playfab_session_ticket,
    )
    return {
        "uploaded": True,
        "saved_at": payload_saved_at,
        "hash": payload_hash,
    }


def _playfab_entry_display_name(entry):
    player_id = str(entry.get("PlayFabId") or "").strip()
    display = str(entry.get("DisplayName") or "").strip()
    if display:
        return display
    if player_id:
        return f"Player {player_id[:8]}"
    return "Anonymous"


def _profile_prestige_resets(profile_payload):
    if not isinstance(profile_payload, dict):
        return 0
    economy_block = profile_payload.get("economy_state", {})
    if not isinstance(economy_block, dict):
        return 0
    try:
        return max(0, int(economy_block.get("prestige_resets", 0)))
    except Exception:
        return 0


def get_global_prestige_resets():
    """Total prestige resets across all dimension profiles (active runtime included)."""
    active_dimension_id = _active_dimension_id()
    try:
        active_resets = max(0, int(economy_state.prestige_resets))
    except Exception:
        active_resets = 0

    total_resets = int(active_resets)
    if not isinstance(dimension_profiles, dict):
        return max(0, int(total_resets))

    counted_ids = {str(active_dimension_id or DEFAULT_DIMENSION_ID).strip().lower()}
    for raw_dim_id, profile_payload in dimension_profiles.items():
        dim_id = str(raw_dim_id or "").strip().lower()
        if not dim_id or dim_id in counted_ids:
            continue
        counted_ids.add(dim_id)
        total_resets += _profile_prestige_resets(profile_payload)
    return max(0, int(total_resets))


def get_prestige_marathon_window(now_ts=None):
    now_value = float(time.time() if now_ts is None else now_ts)
    start_ts = max(0, int(PLAYFAB_PRESTIGE_MARATHON_START_TS))
    end_ts = start_ts + max(1, int(PLAYFAB_PRESTIGE_MARATHON_DURATION_SEC))
    return {
        "start_ts": int(start_ts),
        "end_ts": int(end_ts),
        "is_upcoming": now_value < float(start_ts),
        "is_active": float(start_ts) <= now_value < float(end_ts),
        "is_ended": now_value >= float(end_ts),
    }


def _ensure_prestige_marathon_baseline(now_ts=None):
    global prestige_marathon_baseline_resets
    window = get_prestige_marathon_window(now_ts=now_ts)
    if not bool(window.get("is_active", False)) and not bool(window.get("is_ended", False)):
        return False
    if int(prestige_marathon_baseline_resets) >= 0:
        return False
    current_resets = int(get_global_prestige_resets())
    prestige_marathon_baseline_resets = int(current_resets)
    return True


def get_local_prestige_marathon_contribution(now_ts=None):
    global prestige_marathon_frozen_contribution
    window = get_prestige_marathon_window(now_ts=now_ts)
    if bool(window.get("is_upcoming", False)):
        return 0
    if bool(window.get("is_ended", False)) and int(prestige_marathon_frozen_contribution) >= 0:
        return max(0, int(prestige_marathon_frozen_contribution))
    _ensure_prestige_marathon_baseline(now_ts=now_ts)
    if int(prestige_marathon_baseline_resets) < 0:
        return 0
    current_resets = int(get_global_prestige_resets())
    contribution = max(0, int(current_resets - int(prestige_marathon_baseline_resets)))
    if bool(window.get("is_ended", False)) and int(prestige_marathon_frozen_contribution) < 0:
        prestige_marathon_frozen_contribution = int(contribution)
    return max(0, int(prestige_marathon_frozen_contribution if int(prestige_marathon_frozen_contribution) >= 0 else contribution))


def get_local_prestige_marathon_reached_ts(now_ts=None):
    global prestige_marathon_contribution_reached_ts, prestige_marathon_last_contribution_value
    now_value = int(time.time() if now_ts is None else now_ts)
    window = get_prestige_marathon_window(now_ts=now_value)
    contribution = int(get_local_prestige_marathon_contribution(now_ts=now_value))
    previous = max(0, int(prestige_marathon_last_contribution_value))
    if bool(window.get("is_ended", False)) and int(prestige_marathon_contribution_reached_ts) > 0:
        prestige_marathon_last_contribution_value = int(contribution)
        return max(0, int(prestige_marathon_contribution_reached_ts))
    if contribution > previous:
        prestige_marathon_last_contribution_value = int(contribution)
        if contribution > 0:
            prestige_marathon_contribution_reached_ts = int(now_value)
    elif contribution < previous:
        prestige_marathon_last_contribution_value = int(contribution)
        if contribution <= 0:
            prestige_marathon_contribution_reached_ts = 0
    if contribution > 0 and int(prestige_marathon_contribution_reached_ts) <= 0:
        prestige_marathon_contribution_reached_ts = int(now_value)
    return max(0, int(prestige_marathon_contribution_reached_ts))


def _build_player_display_name_map(entries):
    name_map = {}
    if not isinstance(entries, list):
        return name_map
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        player_id = str(entry.get("PlayFabId") or "").strip()
        if not player_id:
            continue
        name_map[player_id] = _playfab_entry_display_name(entry)
    return name_map


def _compute_prestige_marathon_state(
    goal_progress_map,
    goal_reached_ts_map,
    display_name_map=None,
    previous_state=None,
    now_ts=None,
):
    target = max(1, int(PLAYFAB_PRESTIGE_MARATHON_TARGET_RESETS))
    names = display_name_map if isinstance(display_name_map, dict) else {}
    progress_source = goal_progress_map if isinstance(goal_progress_map, dict) else {}
    reached_source = goal_reached_ts_map if isinstance(goal_reached_ts_map, dict) else {}
    window = get_prestige_marathon_window(now_ts=now_ts)

    normalized = {}
    total_progress = 0
    for player_id, raw_value in progress_source.items():
        clean_id = str(player_id or "").strip()
        if not clean_id:
            continue
        contribution = _non_negative_int(raw_value, default=0)
        if contribution <= 0:
            continue
        normalized[clean_id] = int(contribution)
        total_progress += int(contribution)

    if total_progress < target:
        return {
            "achieved": False,
            "player_id": "",
            "display_name": "",
            "score": 0,
            "updated_ts": 0,
            "total_progress": int(total_progress),
            "window_closed": bool(window.get("is_ended", False)),
        }

    candidates = []
    for player_id, contribution in normalized.items():
        reach_ts = _non_negative_int(reached_source.get(player_id, 0), default=0)
        if reach_ts <= 0:
            reach_ts = 2_147_483_647
        candidates.append((int(-contribution), int(reach_ts), player_id))
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    winner_id = str(candidates[0][2]).strip() if candidates else ""
    winner_contrib = int(normalized.get(winner_id, 0))
    winner_reach_ts = int(candidates[0][1]) if candidates else 0
    if winner_reach_ts >= 2_147_483_647:
        winner_reach_ts = 0
    winner_name = str(names.get(winner_id, "")).strip() or (f"Player {winner_id[:8]}" if winner_id else "Unknown")

    previous = previous_state if isinstance(previous_state, dict) else {}
    if (
        bool(window.get("is_ended", False))
        and bool(previous.get("window_closed", False))
        and bool(previous.get("achieved", False))
        and str(previous.get("player_id", "")).strip()
    ):
        preserved = dict(previous)
        preserved["window_closed"] = True
        preserved["total_progress"] = max(int(total_progress), _non_negative_int(previous.get("total_progress", 0), default=0))
        return preserved

    return {
        "achieved": True,
        "player_id": winner_id,
        "display_name": winner_name,
        "score": int(max(0, winner_contrib)),
        "updated_ts": int(max(0, winner_reach_ts)),
        "total_progress": int(total_progress),
        "window_closed": bool(window.get("is_ended", False)),
    }


def get_playfab_live_presence_window_sec():
    base_window = max(30, int(round(float(PLAYFAB_AUTO_SYNC_INTERVAL_MS) / 1000.0)))
    scaled = int(round(base_window * 3.0))
    return max(
        int(PLAYFAB_LIVE_PRESENCE_MIN_WINDOW_SEC),
        min(int(PLAYFAB_LIVE_PRESENCE_MAX_WINDOW_SEC), scaled),
    )


def estimate_playfab_live_player_count(updated_map=None, now_ts=None):
    source_map = updated_map if isinstance(updated_map, dict) else playfab_cached_updated_by_player
    now_value = float(time.time() if now_ts is None else now_ts)
    now_int = int(now_value)
    max_age = int(get_playfab_live_presence_window_sec())
    count = 0
    seen_ids = set()

    for player_id, raw_ts in source_map.items():
        normalized_id = str(player_id or "").strip()
        if not normalized_id:
            continue
        try:
            stamp = int(raw_ts)
        except Exception:
            continue
        if stamp <= 0:
            continue
        # Guard against minor clock skew between clients.
        if stamp > (now_int + 120):
            stamp = now_int
        if (now_int - stamp) <= max_age:
            count += 1
            seen_ids.add(normalized_id)

    local_id = str(playfab_player_id or "").strip()
    if local_id and local_id not in seen_ids:
        if playfab_last_submit_ts > 0 and (now_value - float(playfab_last_submit_ts)) <= max_age:
            count += 1

    return max(0, int(count))


def _compute_first_billion_state(
    entries,
    updated_map,
    score_hi_map=None,
    score_lo_map=None,
    goal_progress_map=None,
    goal_reached_ts_map=None,
    previous_state=None,
):
    # Once achieved, this event is permanently completed and the original winner keeps the title.
    if isinstance(previous_state, dict):
        prev_won = bool(previous_state.get("achieved", False))
        prev_player_id = str(previous_state.get("player_id", "")).strip()
        if prev_won and prev_player_id:
            prev_name = str(previous_state.get("display_name", "")).strip() or "Unknown"
            try:
                prev_score = int(previous_state.get("score", PLAYFAB_FIRST_BILLION_TARGET))
            except Exception:
                prev_score = int(PLAYFAB_FIRST_BILLION_TARGET)
            try:
                prev_updated = int(previous_state.get("updated_ts", 0))
            except Exception:
                prev_updated = 0
            return {
                "achieved": True,
                "player_id": prev_player_id,
                "display_name": prev_name,
                "score": max(int(PLAYFAB_FIRST_BILLION_TARGET), prev_score),
                "updated_ts": max(0, prev_updated),
            }

    best_by_player = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        player_id = str(entry.get("PlayFabId") or "").strip()
        if not player_id:
            continue
        score = _resolve_playfab_entry_score(
            entry,
            score_hi_map=score_hi_map,
            score_lo_map=score_lo_map,
        )
        if score < PLAYFAB_FIRST_BILLION_TARGET:
            continue
        current_best = best_by_player.get(player_id)
        if current_best is None or score > int(current_best.get("score", 0)):
            best_by_player[player_id] = {
                "entry": entry,
                "score": int(score),
            }

    if not best_by_player:
        return {
            "achieved": False,
            "player_id": "",
            "display_name": "",
            "score": 0,
            "updated_ts": 0,
        }

    candidates = []
    for player_id, best_data in best_by_player.items():
        entry = best_data.get("entry", {}) if isinstance(best_data, dict) else {}
        score = _non_negative_int(best_data.get("score", 0), default=0) if isinstance(best_data, dict) else 0
        raw_ts = updated_map.get(player_id, 0)
        try:
            updated_ts = int(raw_ts)
        except Exception:
            updated_ts = 0
        if updated_ts <= 0:
            # Unknown timestamp goes last in first-to-reach ordering.
            updated_ts = 2_147_483_647
        try:
            position = int(entry.get("Position", 999999))
        except Exception:
            position = 999999
        candidates.append((updated_ts, position, -score, player_id, entry, score))

    candidates.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
    winner_entry = candidates[0][4]
    winner_id = str(winner_entry.get("PlayFabId") or "").strip()
    winner_score = _non_negative_int(candidates[0][5], default=0)
    return {
        "achieved": True,
        "player_id": winner_id,
        "display_name": _playfab_entry_display_name(winner_entry),
        "score": max(0, winner_score),
        "updated_ts": int(candidates[0][0]),
    }


def apply_playfab_cloud_save_payload(remote_payload, announce=True):
    global playfab_local_last_saved_ts
    if not isinstance(remote_payload, dict):
        raise RuntimeError("Cloud payload is invalid.")
    _atomic_write_json(SAVE_FILE, remote_payload)
    try:
        _atomic_write_json(SAVE_BACKUP_FILE, remote_payload)
    except Exception:
        pass
    load_game()
    update_xp_bar()
    update_display(force_panel_refresh=True)
    schedule_achievement_check(force=True)
    try:
        playfab_local_last_saved_ts = float(remote_payload.get("last_saved_ts", playfab_local_last_saved_ts))
    except Exception:
        pass
    if announce:
        notify("☁️ Loaded cloud backup.")


def playfab_submit_lifetime_score(force=False):
    global playfab_last_submitted_score, playfab_last_submitted_score_hi, playfab_last_submitted_score_lo
    global playfab_last_submitted_goal_progress, playfab_last_submitted_goal_reached_ts
    global playfab_last_submitted_cps
    global playfab_last_submitted_level, playfab_last_submitted_prestige
    global playfab_last_submitted_achievements
    global playfab_last_submitted_playtime, playfab_last_submit_ts
    playfab_login(force=False)
    # Submit current cookie bank so leaderboard shows the real current cookie count.
    raw_score_value = int(max(0, round(float(economy_state.cookies))))
    raw_cps_value = int(max(0, round(float(get_cps()))))
    raw_level_value = int(max(1, int(level)))
    # Leaderboard prestige metric should track total reset count across dimensions.
    raw_prestige_value = int(max(0, int(get_global_prestige_resets())))
    raw_achievements_value = int(max(0, int(get_tracked_achievement_counts().get("unlocked", 0))))
    raw_playtime_value = int(max(0, round(float(_get_total_playtime_seconds()))))
    raw_updated_ts = int(time.time())
    baseline_initialized = _ensure_prestige_marathon_baseline(now_ts=raw_updated_ts)
    raw_goal_progress_value = int(get_local_prestige_marathon_contribution(now_ts=raw_updated_ts))
    raw_goal_reached_ts = int(get_local_prestige_marathon_reached_ts(now_ts=raw_updated_ts))
    if baseline_initialized:
        schedule_save(600)
    payload = _build_playfab_statistics_payload(
        raw_score_value,
        raw_cps_value,
        raw_level_value,
        raw_prestige_value,
        raw_updated_ts,
        raw_goal_progress_value,
        raw_goal_reached_ts,
        achievements_raw=raw_achievements_value,
        playtime_raw=raw_playtime_value,
    )
    statistics = list(payload.get("statistics", []))
    values = dict(payload.get("values", {}))
    score_value = int(values.get("score", 0))
    score_hi_value = int(values.get("score_hi", 0))
    score_lo_value = int(values.get("score_lo", 0))
    goal_progress_value = int(values.get("goal_progress", 0))
    goal_reached_ts_value = int(values.get("goal_reached_ts", 0))
    cps_value = int(values.get("cps", 0))
    level_value = int(values.get("level", 1))
    prestige_value = int(values.get("prestige", 0))
    achievements_value = int(values.get("achievements", 0))
    playtime_value = int(values.get("playtime", 0))
    if not statistics:
        raise RuntimeError("Online stats payload is empty after sanitization.")

    should_submit = bool(
        force
        or score_value != int(playfab_last_submitted_score)
        or score_hi_value != int(playfab_last_submitted_score_hi)
        or score_lo_value != int(playfab_last_submitted_score_lo)
        or goal_progress_value != int(playfab_last_submitted_goal_progress)
        or goal_reached_ts_value != int(playfab_last_submitted_goal_reached_ts)
        or cps_value != int(playfab_last_submitted_cps)
        or level_value != int(playfab_last_submitted_level)
        or prestige_value != int(playfab_last_submitted_prestige)
        or achievements_value != int(playfab_last_submitted_achievements)
        or playtime_value != int(playfab_last_submitted_playtime)
    )
    if not should_submit:
        return {"submitted": False, "score": score_value}

    _playfab_post(
        "/Client/UpdatePlayerStatistics",
        {"Statistics": statistics},
        session_ticket=playfab_session_ticket,
    )

    if bool(payload.get("score_split_overflow", False)):
        notify("Leaderboard extended score overflowed; displayed score may be rounded down.")

    playfab_last_submitted_score = score_value
    playfab_last_submitted_score_hi = score_hi_value
    playfab_last_submitted_score_lo = score_lo_value
    playfab_last_submitted_goal_progress = goal_progress_value
    playfab_last_submitted_goal_reached_ts = goal_reached_ts_value
    playfab_last_submitted_cps = cps_value
    playfab_last_submitted_level = level_value
    playfab_last_submitted_prestige = prestige_value
    playfab_last_submitted_achievements = achievements_value
    playfab_last_submitted_playtime = playtime_value
    playfab_last_submit_ts = time.time()
    return {
        "submitted": True,
        "score": score_value,
        "score_hi": score_hi_value,
        "score_lo": score_lo_value,
        "goal_progress": goal_progress_value,
        "goal_reached_ts": goal_reached_ts_value,
        "cps": cps_value,
        "level": level_value,
        "prestige": prestige_value,
        "achievements": achievements_value,
        "playtime": playtime_value,
    }


def playfab_get_leaderboard(max_results=20):
    playfab_login(force=False)
    count = max(1, min(int(max_results), PLAYFAB_LEADERBOARD_MAX_RESULTS))
    stat_name = _sanitize_playfab_stat_name(playfab_stat_name, "HighScore")
    data = _playfab_post(
        "/Client/GetLeaderboard",
        {
            "StatisticName": stat_name,
            "StartPosition": 0,
            "MaxResultsCount": count,
        },
        session_ticket=playfab_session_ticket,
    )
    entries = data.get("Leaderboard", [])
    return entries if isinstance(entries, list) else []


def _playfab_get_stat_lookup(stat_name, max_results=200):
    playfab_login(force=False)
    raw_name = str(stat_name or "").strip()
    if not raw_name:
        return {}
    clean_name = _sanitize_playfab_stat_name(raw_name, raw_name)
    if not clean_name:
        return {}
    count = max(1, min(int(max_results), PLAYFAB_LEADERBOARD_MAX_RESULTS))
    data = _playfab_post(
        "/Client/GetLeaderboard",
        {
            "StatisticName": clean_name,
            "StartPosition": 0,
            "MaxResultsCount": count,
        },
        session_ticket=playfab_session_ticket,
    )
    entries = data.get("Leaderboard", [])
    if not isinstance(entries, list):
        return {}
    result = {}
    for entry in entries:
        player_id = str(entry.get("PlayFabId") or "").strip()
        if not player_id:
            continue
        try:
            result[player_id] = int(entry.get("StatValue", 0))
        except Exception:
            result[player_id] = 0
    return result


def playfab_get_leaderboard_around_player(max_results=7):
    playfab_login(force=False)
    count = max(1, min(int(max_results), PLAYFAB_LEADERBOARD_MAX_RESULTS))
    stat_name = _sanitize_playfab_stat_name(playfab_stat_name, "HighScore")
    data = _playfab_post(
        "/Client/GetLeaderboardAroundPlayer",
        {
            "StatisticName": stat_name,
            "MaxResultsCount": count,
        },
        session_ticket=playfab_session_ticket,
    )
    entries = data.get("Leaderboard", [])
    if not isinstance(entries, list):
        entries = []
    my_entry = None
    for entry in entries:
        if str(entry.get("PlayFabId") or "") == str(playfab_player_id or ""):
            my_entry = entry
            break
    return {"entries": entries, "me": my_entry}


def _build_playfab_snapshot(force_submit=True):
    playfab_login(force=False)
    submit_result = playfab_submit_lifetime_score(force=force_submit)
    top_entries = playfab_get_leaderboard(max_results=PLAYFAB_TOP_RESULTS)
    around = playfab_get_leaderboard_around_player(max_results=PLAYFAB_AROUND_RESULTS)
    goal_progress_map = _playfab_get_stat_lookup(
        playfab_goal_progress_stat_name,
        max_results=PLAYFAB_AUX_STAT_SCAN_RESULTS,
    )
    goal_reached_ts_map = _playfab_get_stat_lookup(
        playfab_goal_reached_ts_stat_name,
        max_results=PLAYFAB_AUX_STAT_SCAN_RESULTS,
    )
    score_hi_map = _playfab_get_stat_lookup(playfab_score_hi_stat_name, max_results=PLAYFAB_AUX_STAT_SCAN_RESULTS)
    score_lo_map = _playfab_get_stat_lookup(playfab_score_lo_stat_name, max_results=PLAYFAB_AUX_STAT_SCAN_RESULTS)
    cps_map = _playfab_get_stat_lookup(playfab_cps_stat_name, max_results=PLAYFAB_AUX_STAT_SCAN_RESULTS)
    level_map = _playfab_get_stat_lookup(playfab_level_stat_name, max_results=PLAYFAB_AUX_STAT_SCAN_RESULTS)
    prestige_map = _playfab_get_stat_lookup(playfab_prestige_stat_name, max_results=PLAYFAB_AUX_STAT_SCAN_RESULTS)
    achievements_map = _playfab_get_stat_lookup(
        playfab_achievements_stat_name,
        max_results=PLAYFAB_AUX_STAT_SCAN_RESULTS,
    )
    playtime_map = _playfab_get_stat_lookup(playfab_playtime_stat_name, max_results=PLAYFAB_AUX_STAT_SCAN_RESULTS)
    updated_map = _playfab_get_stat_lookup(playfab_updated_stat_name, max_results=PLAYFAB_AUX_STAT_SCAN_RESULTS)
    combined_entries = list(top_entries)
    around_entries = around.get("entries", []) if isinstance(around, dict) else []
    if isinstance(around_entries, list):
        combined_entries.extend(around_entries)
    display_name_map = _build_player_display_name_map(combined_entries)
    local_first_billion_state = _compute_first_billion_state(
        combined_entries,
        updated_map,
        score_hi_map=score_hi_map,
        score_lo_map=score_lo_map,
        goal_progress_map=goal_progress_map,
        goal_reached_ts_map=goal_reached_ts_map,
        previous_state=playfab_first_billion_state,
    )
    first_billion_resolution = _resolve_first_billion_state(
        combined_entries,
        updated_map,
        local_first_billion_state,
        score_hi_map=score_hi_map,
        score_lo_map=score_lo_map,
        goal_progress_map=goal_progress_map,
        goal_reached_ts_map=goal_reached_ts_map,
    )
    first_billion_state = dict(first_billion_resolution.get("state", local_first_billion_state))
    first_billion_source = str(first_billion_resolution.get("source", "local")).strip() or "local"
    first_billion_error = str(first_billion_resolution.get("error", "")).strip()
    prestige_marathon_state = _compute_prestige_marathon_state(
        goal_progress_map,
        goal_reached_ts_map,
        display_name_map=display_name_map,
        previous_state=playfab_prestige_marathon_state,
    )

    cloud_result = {
        "pulled": False,
        "applied_remote": False,
        "remote_newer_available": False,
        "remote_saved_at": 0.0,
        "uploaded": False,
        "upload_hash": "",
        "uploaded_saved_at": 0.0,
        "status": "Checking cloud backup...",
    }
    local_payload = _build_save_payload(
        timestamp=playfab_local_last_saved_ts if playfab_local_last_saved_ts > 0 else 0.0
    )
    local_saved_ts = float(local_payload.get("last_saved_ts", 0.0))
    has_local_file = os.path.exists(SAVE_FILE)

    if not playfab_cloud_pull_done:
        pulled = playfab_get_cloud_save()
        cloud_result["pulled"] = True
        if pulled.get("found"):
            remote_saved_at = float(pulled.get("saved_at", 0.0))
            cloud_result["remote_saved_at"] = remote_saved_at
            if remote_saved_at > (local_saved_ts + 1.0):
                if not has_local_file or local_saved_ts <= 0:
                    cloud_result["applied_remote"] = True
                    cloud_result["remote_payload"] = pulled.get("save", {})
                    cloud_result["status"] = "Loaded a newer cloud backup."
                else:
                    cloud_result["remote_newer_available"] = True
                    cloud_result["status"] = "A newer cloud backup is available."
            else:
                cloud_result["status"] = "Your local save is current."
        else:
            cloud_result["status"] = "No cloud backup found yet."

    should_upload_cloud = (
        not cloud_result.get("applied_remote", False)
        and not cloud_result.get("remote_newer_available", False)
    )
    if should_upload_cloud:
        push_result = playfab_push_cloud_save(force=False, save_payload=local_payload)
        cloud_result["uploaded"] = bool(push_result.get("uploaded", False))
        cloud_result["upload_hash"] = str(push_result.get("hash", ""))
        cloud_result["uploaded_saved_at"] = float(push_result.get("saved_at", local_saved_ts))
        if cloud_result["uploaded"]:
            cloud_result["status"] = "Cloud backup uploaded."
        elif push_result.get("reason") == "unchanged":
            cloud_result["status"] = "Cloud backup is already up to date."
        else:
            cloud_result["status"] = "Cloud backup upload skipped."
    elif cloud_result.get("remote_newer_available", False):
        cloud_result["status"] = "A newer cloud backup is available."

    return {
        "submitted": submit_result,
        "top": top_entries,
        "around": around,
        "goal_progress_map": goal_progress_map,
        "goal_reached_ts_map": goal_reached_ts_map,
        "score_hi_map": score_hi_map,
        "score_lo_map": score_lo_map,
        "cps_map": cps_map,
        "level_map": level_map,
        "prestige_map": prestige_map,
        "achievements_map": achievements_map,
        "playtime_map": playtime_map,
        "updated_map": updated_map,
        "first_billion": first_billion_state,
        "first_billion_source": first_billion_source,
        "first_billion_error": first_billion_error,
        "prestige_marathon": prestige_marathon_state,
        "cloud": cloud_result,
        "synced_at": time.time(),
    }


def start_playfab_sync(force_submit=True, reschedule=False):
    global playfab_sync_in_progress, playfab_last_sync_status, playfab_last_sync_error
    global playfab_cached_leaderboard_entries, playfab_cached_around_entries, playfab_cached_me_entry
    global playfab_cached_score_hi_by_player, playfab_cached_score_lo_by_player
    global playfab_cached_goal_progress_by_player, playfab_cached_goal_reached_ts_by_player
    global playfab_cached_cps_by_player, playfab_cached_level_by_player
    global playfab_cached_prestige_by_player, playfab_cached_achievements_by_player
    global playfab_cached_playtime_by_player
    global playfab_cached_updated_by_player
    global playfab_live_player_count, playfab_live_player_last_calc_ts
    global playfab_last_leaderboard_sync_ts, playfab_last_success_sync_ts
    global playfab_sync_fail_streak, playfab_next_sync_due_ts
    if playfab_sync_in_progress:
        if reschedule:
            schedule_playfab_auto_sync(PLAYFAB_AUTO_SYNC_INTERVAL_MS)
        return
    playfab_sync_in_progress = True
    playfab_last_sync_error = ""
    playfab_last_sync_status = "Refreshing leaderboard..."

    def task():
        return _build_playfab_snapshot(force_submit=force_submit)

    def on_success(payload):
        global playfab_sync_in_progress, playfab_last_sync_status
        global playfab_cached_leaderboard_entries, playfab_cached_around_entries, playfab_cached_me_entry
        global playfab_cached_score_hi_by_player, playfab_cached_score_lo_by_player
        global playfab_cached_goal_progress_by_player, playfab_cached_goal_reached_ts_by_player
        global playfab_cached_cps_by_player, playfab_cached_level_by_player
        global playfab_cached_prestige_by_player, playfab_cached_achievements_by_player
        global playfab_cached_playtime_by_player
        global playfab_cached_updated_by_player
        global playfab_live_player_count, playfab_live_player_last_calc_ts
        global playfab_last_leaderboard_sync_ts, playfab_last_success_sync_ts
        global playfab_sync_fail_streak, playfab_next_sync_due_ts
        global playfab_cloud_status, playfab_cloud_last_error, playfab_cloud_last_uploaded_hash
        global playfab_cloud_last_uploaded_ts, playfab_cloud_pull_done, playfab_cloud_remote_newer_available
        global playfab_cloud_remote_saved_ts, playfab_first_billion_state, playfab_first_billion_announced_id
        global playfab_first_billion_source, playfab_first_billion_last_error
        global playfab_prestige_marathon_state, playfab_prestige_marathon_announced_id
        playfab_sync_in_progress = False
        submitted = payload.get("submitted", {})
        playfab_cached_leaderboard_entries = list(payload.get("top", []))
        around_payload = payload.get("around", {})
        playfab_cached_around_entries = list(around_payload.get("entries", [])) if isinstance(around_payload, dict) else []
        playfab_cached_me_entry = around_payload.get("me") if isinstance(around_payload, dict) else None
        playfab_cached_score_hi_by_player = dict(payload.get("score_hi_map", {}))
        playfab_cached_score_lo_by_player = dict(payload.get("score_lo_map", {}))
        playfab_cached_goal_progress_by_player = dict(payload.get("goal_progress_map", {}))
        playfab_cached_goal_reached_ts_by_player = dict(payload.get("goal_reached_ts_map", {}))
        local_player_id = str(playfab_player_id or "").strip()
        if local_player_id and isinstance(submitted, dict):
            playfab_cached_score_hi_by_player[local_player_id] = _non_negative_int(
                submitted.get("score_hi", 0),
                default=0,
            )
            playfab_cached_score_lo_by_player[local_player_id] = _non_negative_int(
                submitted.get("score_lo", 0),
                default=0,
            )
            playfab_cached_goal_progress_by_player[local_player_id] = _non_negative_int(
                submitted.get("goal_progress", 0),
                default=0,
            )
            playfab_cached_goal_reached_ts_by_player[local_player_id] = _non_negative_int(
                submitted.get("goal_reached_ts", 0),
                default=0,
            )
        playfab_cached_cps_by_player = dict(payload.get("cps_map", {}))
        playfab_cached_level_by_player = dict(payload.get("level_map", {}))
        playfab_cached_prestige_by_player = dict(payload.get("prestige_map", {}))
        if local_player_id and isinstance(submitted, dict):
            playfab_cached_cps_by_player[local_player_id] = _non_negative_int(
                submitted.get("cps", 0),
                default=0,
            )
            playfab_cached_level_by_player[local_player_id] = max(
                1,
                _non_negative_int(submitted.get("level", 1), default=1),
            )
            playfab_cached_prestige_by_player[local_player_id] = _non_negative_int(
                submitted.get("prestige", 0),
                default=0,
            )
        playfab_cached_achievements_by_player = dict(payload.get("achievements_map", {}))
        playfab_cached_playtime_by_player = dict(payload.get("playtime_map", {}))
        if local_player_id and isinstance(submitted, dict):
            playfab_cached_achievements_by_player[local_player_id] = _non_negative_int(
                submitted.get("achievements", 0),
                default=0,
            )
        if local_player_id and isinstance(submitted, dict):
            playfab_cached_playtime_by_player[local_player_id] = _non_negative_int(
                submitted.get("playtime", 0),
                default=0,
            )
        playfab_cached_updated_by_player = dict(payload.get("updated_map", {}))
        playfab_live_player_count = estimate_playfab_live_player_count(
            playfab_cached_updated_by_player,
            now_ts=time.time(),
        )
        playfab_live_player_last_calc_ts = time.time()
        previous_winner_id = str(playfab_first_billion_state.get("player_id", ""))
        previous_marathon_winner_id = str(playfab_prestige_marathon_state.get("player_id", ""))
        playfab_first_billion_state = dict(payload.get("first_billion", {}))
        playfab_first_billion_source = str(payload.get("first_billion_source", "local")).strip() or "local"
        playfab_first_billion_last_error = str(payload.get("first_billion_error", "")).strip()
        playfab_prestige_marathon_state = dict(payload.get("prestige_marathon", {}))
        playfab_last_leaderboard_sync_ts = float(payload.get("synced_at", time.time()))
        playfab_last_success_sync_ts = playfab_last_leaderboard_sync_ts
        playfab_sync_fail_streak = 0
        ts_text = time.strftime("%H:%M:%S", time.localtime(playfab_last_leaderboard_sync_ts))

        cloud = payload.get("cloud", {}) if isinstance(payload.get("cloud", {}), dict) else {}
        playfab_cloud_pull_done = True
        playfab_cloud_remote_newer_available = bool(cloud.get("remote_newer_available", False))
        try:
            playfab_cloud_remote_saved_ts = float(cloud.get("remote_saved_at", 0.0))
        except Exception:
            playfab_cloud_remote_saved_ts = 0.0
        playfab_cloud_status = str(cloud.get("status", "Cloud backup updated."))
        playfab_cloud_last_error = ""
        if bool(cloud.get("uploaded", False)):
            playfab_cloud_last_uploaded_hash = str(cloud.get("upload_hash", playfab_cloud_last_uploaded_hash))
            playfab_cloud_last_uploaded_ts = time.time()

        if bool(cloud.get("applied_remote", False)) and isinstance(cloud.get("remote_payload"), dict):
            remote_payload = cloud.get("remote_payload", {})
            try:
                apply_playfab_cloud_save_payload(remote_payload, announce=False)
                notify("☁️ Loaded newer cloud backup.")
                playfab_cloud_status = "Loaded newer cloud backup."
            except Exception as cloud_load_exc:
                playfab_cloud_status = f"Could not load cloud backup: {cloud_load_exc}"
                notify(f"Cloud backup load failed: {cloud_load_exc}")

        winner_id = str(playfab_first_billion_state.get("player_id", ""))
        winner_name = str(playfab_first_billion_state.get("display_name", "")).strip() or "Unknown"
        if bool(playfab_first_billion_state.get("achieved", False)) and winner_id:
            if winner_id != str(playfab_first_billion_announced_id):
                playfab_first_billion_announced_id = winner_id
                queue_random_event_toast(
                    "Community Goal Complete",
                    f"{winner_name} earned the '{PLAYFAB_FIRST_BILLION_TITLE}' title.",
                    icon="👑",
                    accent="#f59e0b",
                    header_fg="#fde68a",
                )
                notify(
                    f"👑 Community goal complete! {winner_name} is now '{PLAYFAB_FIRST_BILLION_TITLE}'."
                )
            elif winner_id != previous_winner_id and winner_id == str(playfab_player_id or ""):
                notify(f"👑 You earned the '{PLAYFAB_FIRST_BILLION_TITLE}' leaderboard title!")

        marathon_winner_id = str(playfab_prestige_marathon_state.get("player_id", "")).strip()
        marathon_winner_name = str(playfab_prestige_marathon_state.get("display_name", "")).strip() or "Unknown"
        marathon_winner_score = _non_negative_int(playfab_prestige_marathon_state.get("score", 0), default=0)
        if bool(playfab_prestige_marathon_state.get("achieved", False)) and marathon_winner_id:
            if marathon_winner_id != str(playfab_prestige_marathon_announced_id):
                playfab_prestige_marathon_announced_id = marathon_winner_id
                queue_random_event_toast(
                    "Prestige Marathon Complete",
                    f"{marathon_winner_name} won '{PLAYFAB_PRESTIGE_MARATHON_TITLE}' "
                    f"with {format_cookies(marathon_winner_score)} resets.",
                    icon="🏁",
                    accent="#0ea5e9",
                    header_fg="#bfdbfe",
                )
                notify(
                    f"🏁 Prestige Marathon complete! {marathon_winner_name} is now "
                    f"'{PLAYFAB_PRESTIGE_MARATHON_TITLE}'."
                )
            elif (
                marathon_winner_id != previous_marathon_winner_id
                and marathon_winner_id == str(playfab_player_id or "")
            ):
                notify(f"🏁 You earned the '{PLAYFAB_PRESTIGE_MARATHON_TITLE}' community title!")

        if bool(submitted.get("submitted", False)):
            submitted_score = _non_negative_int(submitted.get("score", 0), default=0)
            submitted_score_hi = _non_negative_int(submitted.get("score_hi", 0), default=0)
            submitted_score_lo = _non_negative_int(submitted.get("score_lo", 0), default=0)
            submitted_score = max(
                submitted_score,
                (submitted_score_hi * int(PLAYFAB_SCORE_SPLIT_BASE)) + submitted_score_lo,
            )
        else:
            submitted_score = 0
        playfab_last_sync_status = build_sync_status_text(
            ts_text,
            submitted=bool(submitted.get("submitted", False)),
            submitted_score=int(submitted_score),
            live_player_count=int(playfab_live_player_count),
            goal_source=playfab_first_billion_source,
            goal_error=playfab_first_billion_last_error,
            cloud_remote_newer_available=bool(playfab_cloud_remote_newer_available),
            format_cookies=format_cookies,
        )
        try:
            update_community_goal_banner()
        except Exception:
            pass
        if reschedule:
            schedule_playfab_auto_sync(PLAYFAB_AUTO_SYNC_INTERVAL_MS)
        else:
            playfab_next_sync_due_ts = 0.0

    def on_error(exc):
        global playfab_sync_in_progress, playfab_last_sync_error, playfab_last_sync_status
        global playfab_sync_fail_streak
        global playfab_cloud_last_error, playfab_cloud_status
        playfab_sync_in_progress = False
        playfab_sync_fail_streak = int(playfab_sync_fail_streak) + 1
        message = _format_playfab_exception(exc)
        playfab_last_sync_error = message
        playfab_last_sync_status = f"Could not refresh online data: {message}"
        playfab_cloud_last_error = message
        playfab_cloud_status = f"Cloud backup issue: {message}"
        _reset_playfab_session()
        if reschedule:
            schedule_playfab_auto_sync(PLAYFAB_AUTO_SYNC_INTERVAL_MS)

    _run_async_task(task, on_success=on_success, on_error=on_error)


def run_playfab_auto_sync():
    global playfab_auto_sync_job, playfab_next_sync_due_ts
    playfab_auto_sync_job = None
    playfab_next_sync_due_ts = 0.0
    start_playfab_sync(force_submit=True, reschedule=True)


def schedule_playfab_auto_sync(delay_ms=PLAYFAB_AUTO_SYNC_INTERVAL_MS):
    global playfab_auto_sync_job, playfab_next_sync_due_ts
    safe_delay = max(500, int(delay_ms))
    try:
        if playfab_auto_sync_job is not None:
            root.after_cancel(playfab_auto_sync_job)
    except Exception:
        pass
    playfab_auto_sync_job = None
    playfab_next_sync_due_ts = time.time() + (safe_delay / 1000.0)
    try:
        playfab_auto_sync_job = root.after(safe_delay, run_playfab_auto_sync)
    except Exception:
        playfab_auto_sync_job = None
        playfab_next_sync_due_ts = 0.0


def process_timed_random_events(notify_expired=True):
    global crit_frenzy_until_ts, festival_until_ts, nagyapa_blessing_until_ts, xp_frenzy_until_ts
    global level_click_burst_until_ts, level_cps_burst_until_ts, rift_overdrive_until_ts
    now_ts = time.time()
    changed = False

    if crit_frenzy_until_ts > 0 and now_ts >= crit_frenzy_until_ts:
        crit_frenzy_until_ts = 0.0
        changed = True
        if notify_expired:
            play_sfx("event_crit_end")
            queue_random_event_toast(
                "Crit Frenzy Ended",
                "Crit chance returned to normal.",
                icon="🩸",
                accent="#7f1d1d",
                header_fg="#fca5a5",
            )
            notify("🩸 Crit Frenzy ended.")

    if festival_until_ts > 0 and now_ts >= festival_until_ts:
        festival_until_ts = 0.0
        changed = True
        if notify_expired:
            play_sfx("event_festival_end")
            queue_random_event_toast(
                "Festival Time Ended",
                "Shop prices are back to normal.",
                icon="🎊",
                accent="#92400e",
                header_fg="#fcd34d",
            )
            notify("🎊 Festival Time ended. Prices are back to normal.")

    if nagyapa_blessing_until_ts > 0 and now_ts >= nagyapa_blessing_until_ts:
        nagyapa_blessing_until_ts = 0.0
        changed = True
        if notify_expired:
            play_sfx("event_blessing_end")
            queue_random_event_toast(
                "Nagyapa's Blessing Ended",
                "Cookie gains returned to normal.",
                icon="👴",
                accent="#166534",
                header_fg="#86efac",
            )
            notify("👴 Nagyapa's Blessing ended.")

    if xp_frenzy_until_ts > 0 and now_ts >= xp_frenzy_until_ts:
        xp_frenzy_until_ts = 0.0
        changed = True
        if notify_expired:
            play_sfx("event_xp_end")
            queue_random_event_toast(
                "XP Frenzy Ended",
                "XP gain returned to normal.",
                icon="📘",
                accent="#1d4ed8",
                header_fg="#bfdbfe",
            )
            notify("📘 XP Frenzy ended.")

    if level_click_burst_until_ts > 0 and now_ts >= level_click_burst_until_ts:
        level_click_burst_until_ts = 0.0
        changed = True
        if notify_expired:
            queue_level_reward_toast(
                "Click Burst Ended",
                "Click gain returned to normal.",
                icon="⚡",
                accent="#92400e",
                header_fg="#fde68a",
            )
            notify("⚡ Click Burst ended.")

    if level_cps_burst_until_ts > 0 and now_ts >= level_cps_burst_until_ts:
        level_cps_burst_until_ts = 0.0
        changed = True
        if notify_expired:
            queue_level_reward_toast(
                "CPS Burst Ended",
                "Passive CPS returned to normal.",
                icon="🚀",
                accent="#0c4a6e",
                header_fg="#bae6fd",
            )
            notify("🚀 CPS Burst ended.")

    if rift_overdrive_until_ts > 0 and now_ts >= rift_overdrive_until_ts:
        rift_overdrive_until_ts = 0.0
        changed = True
        if notify_expired:
            queue_random_event_toast(
                "Rift Overdrive Ended",
                "Paradox overdrive returned to normal output.",
                icon="🌀",
                accent="#581c87",
                header_fg="#d8b4fe",
            )
            notify("🌀 Rift Overdrive ended.")

    return changed


def update_upgrade_beacon():
    global upgrade_beacon_job, upgrade_beacon_phase
    if not upgrade_beacon_active:
        upgrade_beacon_job = None
        return

    pulse_colors = ["#d9f99d", "#bef264", "#a3e635", "#bef264"]
    color = pulse_colors[upgrade_beacon_phase % len(pulse_colors)]
    upgrade_beacon_phase += 1

    try:
        stats_card.config(highlightthickness=2, highlightbackground=color)
    except Exception:
        pass

    for btn in iter_upgrade_buttons():
        try:
            if bool(getattr(btn, "_economy_is_affordable", False)):
                btn.config(bg=color)
            else:
                btn.config(bg=ECONOMY_BUTTON_DISABLED_BG, fg=UI_TEXT_MUTED)
        except Exception:
            pass

    upgrade_beacon_job = root.after(360, update_upgrade_beacon)


def set_upgrade_beacon(active):
    global upgrade_beacon_active, upgrade_beacon_job
    active_state = bool(active)
    if active_state == upgrade_beacon_active:
        return
    upgrade_beacon_active = active_state

    if not upgrade_beacon_active:
        try:
            if upgrade_beacon_job is not None:
                root.after_cancel(upgrade_beacon_job)
        except Exception:
            pass
        upgrade_beacon_job = None
        try:
            stats_card.config(highlightthickness=1, highlightbackground=UI_BORDER)
        except Exception:
            pass
        for btn in iter_upgrade_buttons():
            try:
                if bool(getattr(btn, "_economy_is_affordable", False)):
                    btn.config(bg=ECONOMY_BUTTON_BG, fg="#14532d")
                else:
                    btn.config(bg=ECONOMY_BUTTON_DISABLED_BG, fg=UI_TEXT_MUTED)
            except Exception:
                pass
        return

    update_upgrade_beacon()


def get_cps():
    cps_value = float(economy_engine.total_passive_cps(economy_state))
    cps_value *= _active_dimension_modifier("passive_cps_multiplier", 1.0)
    cps_value *= _paradox_upgrade_multiplier("rift_forge")
    if _active_dimension_id() == CHRONO_RIFT_ID and is_rift_overdrive_active():
        cps_value *= RIFT_OVERDRIVE_MULTIPLIER
    if is_level_cps_burst_active():
        cps_value *= LEVEL_CPS_BURST_MULTIPLIER
    cps_value *= get_momentum_passive_multiplier()
    return cps_value


def get_offline_earnings_multiplier():
    cfg = PRESTIGE_SHOP_UPGRADES.get("offline_multiplier", {})
    step = max(0.0, float(cfg.get("step", 0.0)))
    level = max(0, int(get_prestige_shop_level("offline_multiplier")))
    # Absolute percentage-point growth: 1% base + 2% per level (not multiplicative).
    value = float(OFFLINE_EARNINGS_MULTIPLIER) + (step * level)
    return max(0.0, min(1.0, value))


def get_merchant_win_chance():
    cfg = PRESTIGE_SHOP_UPGRADES.get("friendship_upgrade", {})
    step = max(0.0, float(cfg.get("step", 0.0)))
    max_chance = max(0.0, min(1.0, float(cfg.get("max_chance", 0.55))))
    base_chance = max(0.0, min(1.0, float(MERCHANT_WIN_CHANCE)))
    level = max(0, int(get_prestige_shop_level("friendship_upgrade")))
    boosted_chance = base_chance + (step * level)
    return max(0.0, min(max_chance, max(base_chance, boosted_chance)))


def get_crit_chance():
    if is_crit_frenzy_active():
        return 1.0
    return _crit_chance_for_state(economy_state)


def get_crit_multiplier():
    return economy_engine.crit_multiplier(economy_state)


def get_xp_gain_multiplier():
    base_xp = float(economy_engine.xp_gain_multiplier(economy_state))
    base_xp *= _active_dimension_modifier("xp_gain_multiplier", 1.0)
    base_xp *= _paradox_upgrade_multiplier("anomaly_brain")
    prestige_xp = float(get_prestige_shop_multiplier("xp_boost_prestige"))
    event_xp = XP_FRENZY_GAIN_MULTIPLIER if is_xp_frenzy_active() else 1.0
    return max(0.0, base_xp * prestige_xp * event_xp)


def crit_chance_upgrade_cost(level_num):
    return economy_engine.next_upgrade_cost("crit_chance", level_num)


def crit_power_upgrade_cost(level_num):
    return economy_engine.next_upgrade_cost("crit_power", level_num)


def xp_boost_upgrade_cost(level_num):
    return economy_engine.next_upgrade_cost("xp_boost", level_num)


def apply_click_upgrade_scaling(levels=1):
    previous_level = int(max(0, economy_state.click_upgrade_level))
    target_level = previous_level + int(max(0, levels))
    economy_state.click_upgrade_level = min(
        get_upgrade_level_cap("click_power"),
        target_level,
    )
    sync_legacy_economy_fields()
    return max(0, int(economy_state.click_upgrade_level) - previous_level)


def refresh_upgrades_panel_theme(bg_color=None):
    """Apply a consistent polished style for the economy panel."""
    panel_bg = ECONOMY_PANEL_BG
    row_bg = ECONOMY_CARD_BG
    try:
        right_panel.config(bg=panel_bg)
    except Exception:
        pass
    if upgrades_canvas is not None:
        try:
            upgrades_canvas.config(bg=panel_bg)
        except Exception:
            pass
    if shop_sidebar_header is not None and shop_sidebar_header.winfo_exists():
        try:
            shop_sidebar_header.config(bg=panel_bg)
        except Exception:
            pass

    for widget_name in ("upgrades_content_frame", "upgrades_title"):
        widget = globals().get(widget_name)
        if widget is not None:
            try:
                if widget_name == "upgrades_title":
                    widget.config(bg=panel_bg, fg=UI_TEXT_PRIMARY)
                else:
                    widget.config(bg=panel_bg)
            except Exception:
                pass

    for section_label in economy_section_labels:
        try:
            section_label.config(bg=panel_bg, fg=UI_TEXT_MUTED)
        except Exception:
            pass

    if buy_mode_selector_card is not None and buy_mode_selector_card.winfo_exists():
        try:
            buy_mode_selector_card.config(bg="#e0ecff", highlightbackground="#bfdbfe")
            for child in buy_mode_selector_card.winfo_children():
                if isinstance(child, tk.Frame):
                    child.config(bg="#e0ecff")
                    for grandchild in child.winfo_children():
                        if isinstance(grandchild, tk.Label):
                            if grandchild is buy_mode_status_label:
                                grandchild.config(bg="#e0ecff", fg="#1d4ed8")
                            else:
                                grandchild.config(bg="#e0ecff", fg="#1e3a8a")
                elif isinstance(child, tk.Label):
                    child.config(bg="#e0ecff", fg="#334155")
        except Exception:
            pass
        _refresh_buy_mode_selector_visuals()

    for frame in economy_item_frames.values():
        try:
            _cancel_widget_job(frame, "_economy_row_anim_job")
            frame.config(bg=row_bg, highlightthickness=1, highlightbackground=UI_BORDER)
        except Exception:
            pass
    for label in building_info_labels.values():
        try:
            label.config(bg=row_bg, fg=UI_TEXT_PRIMARY)
        except Exception:
            pass
    for label in economy_upgrade_info_labels.values():
        try:
            label.config(bg=row_bg, fg=UI_TEXT_PRIMARY)
        except Exception:
            pass
    for item_key in list(economy_pin_buttons.keys()):
        _refresh_pin_button_visual(item_key)
    for btn in iter_upgrade_buttons():
        try:
            style_economy_button(btn)
            if btn.cget("state") != "normal":
                btn.config(bg=ECONOMY_BUTTON_DISABLED_BG, fg=UI_TEXT_MUTED)
        except Exception:
            pass


def _upgrade_name(upgrade_id):
    return economy_engine.config.upgrades[upgrade_id].get("name", upgrade_id.replace("_", " ").title())


def _build_purchase_models():
    def _xp_gain_with_prestige_shop(state_obj):
        base_xp = float(economy_engine.xp_gain_multiplier(state_obj))
        dimension_xp = _active_dimension_modifier("xp_gain_multiplier", 1.0)
        prestige_xp = float(get_prestige_shop_multiplier("xp_boost_prestige"))
        return max(0.0, base_xp * dimension_xp * prestige_xp)

    def _building_name_for_dimension(building_id, building_def):
        fallback = str((building_def or {}).get("name", building_id))
        return get_building_display_name(building_id, fallback_name=fallback)

    models = build_purchase_row_models(
        engine=economy_engine,
        state=economy_state,
        current_cookies=clicks,
        apply_purchase_price_modifiers=apply_purchase_price_modifiers,
        format_cookies=format_cookies,
        upgrade_name=_upgrade_name,
        crit_chance_cap=get_crit_chance_cap(max_level_hint=get_upgrade_level_cap("crit_chance")),
        crit_click_chance_base=CRIT_CLICK_CHANCE,
        crit_chance_step=CRIT_CHANCE_STEP,
        xp_boost_step=XP_BOOST_STEP,
        building_name=_building_name_for_dimension,
        upgrade_max_level_resolver=get_upgrade_level_cap,
        xp_gain_multiplier_resolver=_xp_gain_with_prestige_shop,
    )
    for model in models:
        if model.item_type != "upgrade" or str(model.item_id) != "crit_chance":
            continue
        current_level = int(_current_upgrade_level("crit_chance"))
        if _crit_chance_level_has_effect(current_level):
            continue
        max_level = int(get_upgrade_level_cap("crit_chance"))
        model.actionable = False
        model.enabled = False
        model.cost = None
        model.needed_cookies = None
        model.button_text = "Crit Chance Hard Capped"
        model.info_text = "\n".join(
            (
                f"{model.name} | Level: {current_level}/{max_level}",
                f"Status: HARD CAP ({get_crit_chance_cap(max_level_hint=max_level) * 100.0:.1f}%)",
            )
        )
    return models


def refresh_upgrades_panel():
    selected_mode = _normalize_buy_mode(buy_mode)
    _set_buy_mode_status_text(selected_mode)
    _refresh_buy_mode_selector_visuals()
    refresh_pinned_purchase_layout()

    row_models = _build_purchase_models()
    for model in row_models:
        item_key = _purchase_key(model.item_type, model.item_id)
        if model.item_type == "building":
            info = building_info_labels.get(model.item_id)
            button_widget = building_buy_buttons.get(model.item_id)
            apply_building_button_icon(button_widget, model.item_id)
        else:
            info = economy_upgrade_info_labels.get(model.item_id)
            button_widget = economy_upgrade_buy_buttons.get(model.item_id)
        if info is None or button_widget is None:
            continue
        info_text = str(model.info_text)
        button_text = str(model.button_text)
        enabled = bool(model.enabled)

        if bool(model.actionable):
            if model.item_type == "building":
                plan = _preview_building_bulk_plan(model.item_id, mode_key=selected_mode)
            else:
                plan = _preview_upgrade_bulk_plan(model.item_id, mode_key=selected_mode)
            button_text = _build_bulk_button_text(model.name, plan)
            enabled = bool(plan.get("can_buy", False))
            blocked_reason = str(plan.get("blocked_reason", "")).strip()
            if blocked_reason and not bool(plan.get("can_buy", False)):
                button_text = f"{model.name} Hard Capped"
                enabled = False
            info_text = _set_info_second_line(info_text, _build_scaled_next_info_line(model, plan))

        event_line = _format_purchase_event_impact_line(model.item_type, model.item_id)
        if event_line:
            info_text = f"{info_text}\n{event_line}"

        if item_key in pinned_purchase_keys:
            first_line, sep, rest = str(info_text).partition("\n")
            info_text = f"★ {first_line}"
            if sep:
                info_text = f"{info_text}\n{rest}"

        info.config(text=info_text)
        set_economy_button_state(
            button_widget,
            enabled=enabled,
            text=button_text,
            keep_clickable=bool(model.actionable),
        )
        _set_row_affordability_visual(item_key, bool(model.actionable and enabled))

    if prestige_button is not None:
        projection = get_projected_prestige_gain_with_shop_bonus(economy_state)
        prestige_status_var.set(
            (
                f"Prestige: +{format_pp(projection['gain_points'])} | "
                f"x{projection['post_reset_multiplier']:.2f} total"
            )
        )
        prestige_button.config(state="normal")
    refresh_responsive_wraps()


def get_upgrade_hint_text():
    row_models = _build_purchase_models()
    selected_mode = _normalize_buy_mode(buy_mode)
    if selected_mode == "x1":
        return build_stats_hint_text_from_models(
            row_models,
            format_cookies=format_cookies,
            max_preview=2,
        )

    actionable_with_plans = []
    for model in row_models:
        if not bool(model.actionable):
            continue
        if model.item_type == "building":
            plan = _preview_building_bulk_plan(model.item_id, mode_key=selected_mode)
        else:
            plan = _preview_upgrade_bulk_plan(model.item_id, mode_key=selected_mode)
        actionable_with_plans.append((model, plan))

    affordable = [
        (model, plan)
        for model, plan in actionable_with_plans
        if bool(plan.get("can_buy", False))
    ]
    affordable.sort(key=lambda item: (int(item[1].get("total_cost", 0)), item[0].name.lower()))
    mode_label = _buy_mode_display(selected_mode)

    if affordable:
        labels = [
            f"{model.name} ({format_cookies(int(plan.get('total_cost', 0)))})"
            for model, plan in affordable
        ]
        if len(labels) == 1:
            return f"Purchase ready ({mode_label})! {labels[0]}", True
        preview_count = 2
        if len(labels) > preview_count:
            return (
                f"Purchases ready ({mode_label})! {' | '.join(labels[:preview_count])} | +{len(labels) - preview_count} more",
                True,
            )
        return f"Purchases ready ({mode_label})! {' | '.join(labels)}", True

    if not actionable_with_plans:
        return "No unlocked purchases available yet.", False

    actionable_with_plans.sort(
        key=lambda item: (
            int(item[1].get("missing_cookies", 0)),
            int(item[1].get("total_cost", item[1].get("first_cost", 0))),
            item[0].name.lower(),
        )
    )
    next_model, next_plan = actionable_with_plans[0]
    needed = max(0, int(next_plan.get("missing_cookies", next_plan.get("first_cost", 0))))
    return f"Next {mode_label} {next_model.name} in {format_cookies(needed)} cookies", False


def get_community_goal_snapshot():
    target = max(1, int(PLAYFAB_PRESTIGE_MARATHON_TARGET_RESETS))
    now_ts = time.time()
    window = get_prestige_marathon_window(now_ts=now_ts)
    name_entries = list(playfab_cached_leaderboard_entries) + list(playfab_cached_around_entries)
    if isinstance(playfab_cached_me_entry, dict):
        name_entries.append(playfab_cached_me_entry)
    display_name_map = _build_player_display_name_map(name_entries)
    progress_source = (
        playfab_cached_goal_progress_by_player
        if isinstance(playfab_cached_goal_progress_by_player, dict)
        else {}
    )
    reached_source = (
        playfab_cached_goal_reached_ts_by_player
        if isinstance(playfab_cached_goal_reached_ts_by_player, dict)
        else {}
    )

    total_progress = 0
    ranked = []
    for player_id, raw_value in progress_source.items():
        clean_id = str(player_id or "").strip()
        if not clean_id:
            continue
        contribution = _non_negative_int(raw_value, default=0)
        if contribution <= 0:
            continue
        total_progress += int(contribution)
        reached_ts = _non_negative_int(reached_source.get(clean_id, 0), default=0)
        if reached_ts <= 0:
            reached_ts = 2_147_483_647
        ranked.append((int(-contribution), int(reached_ts), clean_id, int(contribution)))
    ranked.sort(key=lambda item: (item[0], item[1], item[2]))

    leader_id = str(ranked[0][2]).strip() if ranked else ""
    leader_score = int(ranked[0][3]) if ranked else 0
    leader_name = (
        str(display_name_map.get(leader_id, "")).strip()
        or (f"Player {leader_id[:8]}" if leader_id else "No leader yet")
    )

    achieved = bool(playfab_prestige_marathon_state.get("achieved", False))
    winner_id = str(playfab_prestige_marathon_state.get("player_id", "")).strip()
    winner_name = str(playfab_prestige_marathon_state.get("display_name", "")).strip()
    winner_score = _non_negative_int(playfab_prestige_marathon_state.get("score", 0), default=0)
    if achieved:
        if not winner_id and leader_id:
            winner_id = leader_id
        if not winner_name:
            winner_name = str(display_name_map.get(winner_id, "")).strip() or "Unknown"
        winner_score = max(winner_score, int(leader_score))
    else:
        winner_id = ""
        winner_name = "Unknown"
        winner_score = 0

    remaining = max(0, target - int(total_progress))
    progress = 1.0 if achieved else min(1.0, max(0.0, total_progress / float(target)))
    time_left_sec = max(0, int(window.get("end_ts", 0)) - int(now_ts))

    return {
        "target": target,
        "achieved": achieved,
        "winner_name": winner_name,
        "winner_id": winner_id,
        "winner_score": winner_score,
        "leader_name": leader_name,
        "top_score": int(leader_score),
        "total_progress": int(total_progress),
        "remaining": remaining,
        "progress": progress,
        "is_local_winner": bool(winner_id and winner_id == str(playfab_player_id or "")),
        "source": "local",
        "source_error": "",
        "event_name": PLAYFAB_PRESTIGE_MARATHON_EVENT_NAME,
        "event_title": PLAYFAB_PRESTIGE_MARATHON_TITLE,
        "duration_sec": int(PLAYFAB_PRESTIGE_MARATHON_DURATION_SEC),
        "expected_pace": str(PLAYFAB_PRESTIGE_MARATHON_EXPECTED_PACE),
        "window_start_ts": int(window.get("start_ts", 0)),
        "window_end_ts": int(window.get("end_ts", 0)),
        "window_upcoming": bool(window.get("is_upcoming", False)),
        "window_active": bool(window.get("is_active", False)),
        "window_ended": bool(window.get("is_ended", False)),
        "time_left_sec": int(time_left_sec),
    }


def update_community_goal_banner():
    global community_goal_last_signature, community_goal_progress_fill_id
    global community_goal_banner_apply_count, community_goal_banner_skip_count, community_goal_fast_signature
    if community_goal_card is None or not community_goal_card.winfo_exists():
        return
    if not community_goal_card.winfo_ismapped():
        return
    if community_goal_progress_canvas is None or not community_goal_progress_canvas.winfo_exists():
        return
    if community_goal_title_var is None or community_goal_detail_var is None or community_goal_progress_var is None:
        return

    fast_signature = (
        int(time.time()),
        int(playfab_last_success_sync_ts),
        bool(playfab_sync_in_progress),
        int(_non_negative_int(playfab_prestige_marathon_state.get("updated_ts", 0), default=0)),
        int(_non_negative_int(playfab_prestige_marathon_state.get("score", 0), default=0)),
        int(len(playfab_cached_goal_progress_by_player)) if isinstance(playfab_cached_goal_progress_by_player, dict) else 0,
        int(len(playfab_cached_goal_reached_ts_by_player)) if isinstance(playfab_cached_goal_reached_ts_by_player, dict) else 0,
    )
    if not COOKIE_DISABLE_UI_GATING and fast_signature == community_goal_fast_signature:
        community_goal_banner_skip_count += 1
        return
    community_goal_fast_signature = fast_signature

    snapshot = get_community_goal_snapshot()
    event_name = str(snapshot.get("event_name", PLAYFAB_PRESTIGE_MARATHON_EVENT_NAME)).strip() or PLAYFAB_PRESTIGE_MARATHON_EVENT_NAME
    event_title = str(snapshot.get("event_title", PLAYFAB_PRESTIGE_MARATHON_TITLE)).strip() or PLAYFAB_PRESTIGE_MARATHON_TITLE
    time_left_sec = _non_negative_int(snapshot.get("time_left_sec", 0), default=0)
    time_left_text = _format_duration_compact(time_left_sec)
    start_text = ""
    if bool(snapshot.get("window_upcoming", False)):
        start_text = format_unix_timestamp(snapshot.get("window_start_ts", 0))
    view = build_community_goal_banner_view(
        snapshot,
        event_name=event_name,
        event_title=event_title,
        time_left_text=time_left_text,
        start_text=start_text,
        format_cookies=format_cookies,
    )
    title_text = str(view.get("title_text", ""))
    detail_text = str(view.get("detail_text", ""))
    percent_text = str(view.get("percent_text", "0.0%"))
    progress = max(0.0, min(1.0, float(view.get("progress", 0.0))))
    card_bg = str(view.get("card_bg", "#1e1b4b"))
    border_color = str(view.get("border_color", "#4338ca"))
    title_fg = str(view.get("title_fg", "#e0e7ff"))
    detail_fg = str(view.get("detail_fg", "#c7d2fe"))
    progress_track_bg = str(view.get("progress_track_bg", "#111827"))
    progress_track_border = str(view.get("progress_track_border", "#4f46e5"))
    progress_fill_color = str(view.get("progress_fill_color", "#6366f1"))
    button_bg = str(view.get("button_bg", "#c7d2fe"))
    button_fg = str(view.get("button_fg", "#312e81"))

    try:
        community_goal_progress_canvas.update_idletasks()
    except Exception:
        pass
    canvas_w = max(2, int(community_goal_progress_canvas.winfo_width()))
    canvas_h = max(2, int(community_goal_progress_canvas.winfo_height()))
    signature = (
        title_text,
        detail_text,
        percent_text,
        round(progress, 5),
        card_bg,
        border_color,
        progress_fill_color,
        canvas_w,
        canvas_h,
    )
    if signature == community_goal_last_signature:
        community_goal_banner_skip_count += 1
        return
    community_goal_last_signature = signature
    community_goal_banner_apply_count += 1

    community_goal_title_var.set(title_text)
    community_goal_detail_var.set(detail_text)
    community_goal_progress_var.set(percent_text)

    for widget in (
        community_goal_card,
        community_goal_header,
        community_goal_title_label,
        community_goal_detail_label,
        community_goal_progress_row,
        community_goal_progress_label,
    ):
        if widget is None:
            continue
        try:
            widget.config(bg=card_bg)
        except Exception:
            pass

    try:
        community_goal_card.config(highlightbackground=border_color)
    except Exception:
        pass
    try:
        community_goal_title_label.config(fg=title_fg)
    except Exception:
        pass
    try:
        community_goal_detail_label.config(fg=detail_fg)
    except Exception:
        pass
    if community_goal_open_button is not None:
        try:
            community_goal_open_button.config(
                bg=button_bg,
                fg=button_fg,
                activebackground=_blend_color(button_bg, "#ffffff", 0.18),
                activeforeground=button_fg,
            )
        except Exception:
            pass
    try:
        community_goal_progress_canvas.config(bg=progress_track_bg, highlightbackground=progress_track_border)
    except Exception:
        pass
    try:
        if community_goal_progress_fill_id is None:
            community_goal_progress_fill_id = community_goal_progress_canvas.create_rectangle(
                1,
                1,
                1,
                canvas_h - 1,
                fill=progress_fill_color,
                outline="",
            )
        fill_w = max(1, int((canvas_w - 2) * progress))
        community_goal_progress_canvas.coords(community_goal_progress_fill_id, 1, 1, 1 + fill_w, canvas_h - 1)
        community_goal_progress_canvas.itemconfig(community_goal_progress_fill_id, fill=progress_fill_color, outline="")
    except Exception:
        pass


def _refresh_upgrades_panel_now():
    global ui_panel_refresh_job, ui_last_panel_refresh_ts
    ui_panel_refresh_job = None
    refresh_upgrades_panel()
    ui_last_panel_refresh_ts = time.perf_counter()


def _schedule_upgrades_panel_refresh():
    global ui_panel_refresh_job
    now = time.perf_counter()
    elapsed = now - ui_last_panel_refresh_ts
    if elapsed >= UI_PANEL_REFRESH_MIN_INTERVAL_SEC:
        _refresh_upgrades_panel_now()
        return
    if ui_panel_refresh_job is not None:
        return
    delay_ms = max(1, int((UI_PANEL_REFRESH_MIN_INTERVAL_SEC - elapsed) * 1000))
    try:
        ui_panel_refresh_job = root.after(delay_ms, _refresh_upgrades_panel_now)
    except Exception:
        ui_panel_refresh_job = None


def _set_display_var_cached(cache_key, variable, value):
    global update_display_var_set_count, update_display_var_skip_count
    if variable is None:
        return False
    if (not COOKIE_DISABLE_UI_GATING) and update_display_value_cache.get(cache_key) == value:
        update_display_var_skip_count += 1
        return False
    try:
        variable.set(value)
    except Exception:
        return False
    update_display_value_cache[cache_key] = value
    update_display_var_set_count += 1
    return True


def _set_widget_config_cached(cache_key, widget, **kwargs):
    global update_display_widget_set_count, update_display_widget_skip_count
    if widget is None:
        return False
    signature = tuple(sorted(kwargs.items()))
    if (not COOKIE_DISABLE_UI_GATING) and update_display_value_cache.get(cache_key) == signature:
        update_display_widget_skip_count += 1
        return False
    try:
        widget.config(**kwargs)
    except Exception:
        return False
    update_display_value_cache[cache_key] = signature
    update_display_widget_set_count += 1
    return True


def _update_display_event_section():
    _set_display_var_cached("display:active_event_counter", active_event_counter_var, get_active_event_counter_text())
    refresh_active_event_counter_visual()


def _update_display_notifications_section():
    _update_activity_ticker_from_notifications()
    if compact_ui_enabled and not compact_activity_expanded:
        return
    if notifications_text is None or not notifications_text.winfo_exists():
        return
    if int(notifications_rendered_count) == int(len(notifications)):
        return
    _render_notifications_text(force_rebuild=True)


def _update_display_banner_section():
    update_community_goal_banner()


def _update_display_economy_live_section(force_panel_refresh=False):
    _set_display_var_cached("display:stats_cookies", stats_cookies_var, f"{format_cookies(clicks)} cookies")
    if COOKIE_DISABLE_UI_GATING:
        stats_buildings_var.set(f"Buildings: {int(get_total_buildings_owned()):,}")
    else:
        _set_display_var_cached("display:stats_buildings", stats_buildings_var, f"Buildings: {int(get_total_buildings_owned()):,}")
    active_dim_id = _active_dimension_id()
    show_chrono_ui = _should_show_chrono_ui()
    _set_display_var_cached("display:stats_dimension", stats_dimension_var, f"Dimension: {_active_dimension_name()}")
    if show_chrono_ui:
        shard_text = f"Chrono Shards: {format_chrono_shards(chrono_shards)}"
        if float(rift_event_next_due_ts) > time.time():
            shard_eta = max(0, int(round(float(rift_event_next_due_ts) - time.time())))
            shard_text += f" | Rift in {_format_duration_compact(shard_eta)}"
        _set_display_var_cached("display:stats_shards", stats_shards_var, shard_text)
    if stats_dimension_label is not None:
        try:
            dim_fg = "#7c3aed" if active_dim_id != DEFAULT_DIMENSION_ID else "#1e3a8a"
            _set_widget_config_cached("display:stats_dimension_label_fg", stats_dimension_label, fg=dim_fg)
        except Exception:
            pass
    if stats_shards_label is not None:
        try:
            if compact_ui_enabled:
                if stats_shards_label.winfo_manager():
                    stats_shards_label.pack_forget()
            elif show_chrono_ui:
                shard_fg = "#c026d3"
                _set_widget_config_cached("display:stats_shards_label_fg", stats_shards_label, fg=shard_fg)
                if not stats_shards_label.winfo_manager():
                    stats_shards_label.pack(
                        anchor="w",
                        padx=10,
                        pady=(1, 0),
                        before=stats_live_players_label,
                    )
            elif stats_shards_label.winfo_manager():
                stats_shards_label.pack_forget()
        except Exception:
            pass
    if chrono_shop_button is not None and chrono_shop_button.winfo_exists():
        try:
            if show_chrono_ui:
                if not chrono_shop_button.winfo_manager():
                    chrono_shop_button.pack(side=tk.LEFT, padx=(0, 0))
            elif chrono_shop_button.winfo_manager():
                chrono_shop_button.pack_forget()
        except Exception:
            pass
    _set_display_var_cached(
        "display:stats_click_value",
        stats_click_value_var,
        f"Click value: {format_cookies(max(1, int(round(get_effective_click_value()))))} | "
        f"Crit: {get_crit_chance() * 100:.1f}% x{get_crit_multiplier():.2f}"
    )
    event_status_suffix = format_event_status_suffix()
    passive_cps_value = max(0.0, float(get_cps()))
    hand_cps_value = max(0.0, float(get_hand_cps()))
    total_cps_value = passive_cps_value + hand_cps_value
    _set_display_var_cached(
        "display:stats_cps",
        stats_cps_var,
        f"Cookies per second: {format_cookies(max(0, int(round(total_cps_value))))} "
        f"({format_cookies(max(0, int(round(hand_cps_value))))} by hand) | "
        f"XP gain: x{get_xp_gain_multiplier():.2f}{event_status_suffix}"
    )
    live_window = int(get_playfab_live_presence_window_sec())
    live_count = int(estimate_playfab_live_player_count(playfab_cached_updated_by_player, now_ts=time.time()))
    if playfab_last_success_sync_ts <= 0:
        live_text = "LIVE: connecting..."
        live_color = UI_TEXT_MUTED
    elif playfab_sync_in_progress:
        live_text = f"LIVE: {live_count} players ({live_window}s) • syncing..."
        live_color = "#1d4ed8"
    else:
        live_text = f"LIVE: {live_count} players ({live_window}s)"
        live_color = "#16a34a" if live_count > 0 else UI_TEXT_MUTED
    _set_display_var_cached("display:stats_live_players", stats_live_players_var, live_text)
    if stats_live_players_label is not None:
        try:
            if compact_ui_enabled:
                if stats_live_players_label.winfo_manager():
                    stats_live_players_label.pack_forget()
            else:
                _set_widget_config_cached("display:stats_live_players_label_fg", stats_live_players_label, fg=live_color)
        except Exception:
            pass
    hint_text, any_affordable = get_upgrade_hint_text()
    _set_display_var_cached("display:stats_upgrade_hint", stats_upgrade_hint_var, hint_text)
    refresh_click_power_card()
    if stats_upgrade_hint_label is not None:
        _set_widget_config_cached(
            "display:stats_upgrade_hint_label_fg",
            stats_upgrade_hint_label,
            fg="#166534" if any_affordable else UI_TEXT_MUTED,
        )
    set_upgrade_beacon(any_affordable)
    if force_panel_refresh:
        _refresh_upgrades_panel_now()
    else:
        _schedule_upgrades_panel_refresh()


def update_display(force_panel_refresh=False, include_timed_logic=True, dirty_sections=UI_DIRTY_SECTION_ALL):
    global update_display_timed_logic_count, update_display_light_count
    global update_display_timed_logic_total_ms, update_display_light_total_ms
    start_perf = time.perf_counter()
    safe_sections = int(dirty_sections) if dirty_sections is not None else int(UI_DIRTY_SECTION_ALL)
    if safe_sections <= 0:
        safe_sections = int(UI_DIRTY_SECTION_ALL)
    sync_legacy_economy_fields()
    if include_timed_logic:
        process_timed_random_events()
        update_click_power_state()
        safe_sections = int(UI_DIRTY_SECTION_ALL)
    if safe_sections & UI_DIRTY_SECTION_ECONOMY_LIVE:
        _update_display_economy_live_section(force_panel_refresh=force_panel_refresh)
    if safe_sections & UI_DIRTY_SECTION_EVENT_VISUAL:
        _update_display_event_section()
    if safe_sections & UI_DIRTY_SECTION_BANNER:
        _update_display_banner_section()
    if safe_sections & UI_DIRTY_SECTION_NOTIFICATIONS:
        _update_display_notifications_section()
    elapsed_ms = (time.perf_counter() - start_perf) * 1000.0
    if include_timed_logic:
        update_display_timed_logic_count += 1
        update_display_timed_logic_total_ms += elapsed_ms
    else:
        update_display_light_count += 1
        update_display_light_total_ms += elapsed_ms


def _run_playtime_counter_refresh():
    global playtime_counter_job
    playtime_counter_job = None
    try:
        refresh_playtime_counter_label()
    except Exception:
        pass
    try:
        playtime_counter_job = root.after(PLAYTIME_COUNTER_REFRESH_MS, _run_playtime_counter_refresh)
    except Exception:
        playtime_counter_job = None


def _run_scheduled_save():
    global scheduled_save_job
    scheduled_save_job = None
    _set_save_status("saving")
    save_game()


def schedule_save(delay_ms=SAVE_DEBOUNCE_MS):
    global scheduled_save_job
    try:
        if scheduled_save_job is not None:
            root.after_cancel(scheduled_save_job)
    except Exception:
        pass
    scheduled_save_job = None
    safe_delay = max(120, int(delay_ms))
    _set_save_status("queued")
    try:
        scheduled_save_job = root.after(safe_delay, _run_scheduled_save)
    except Exception:
        save_game()


def _run_scheduled_achievement_check():
    global achievement_check_job, last_achievement_check_ts
    achievement_check_job = None
    check_achievements()
    last_achievement_check_ts = time.perf_counter()


def schedule_achievement_check(force=False):
    global achievement_check_job, last_achievement_check_ts
    now = time.perf_counter()
    if force or (now - last_achievement_check_ts) >= ACHIEVEMENT_CHECK_MIN_INTERVAL_SEC:
        if achievement_check_job is not None:
            try:
                root.after_cancel(achievement_check_job)
            except Exception:
                pass
            achievement_check_job = None
        check_achievements()
        last_achievement_check_ts = now
        return
    if achievement_check_job is not None:
        return
    delay_ms = max(1, int((ACHIEVEMENT_CHECK_MIN_INTERVAL_SEC - (now - last_achievement_check_ts)) * 1000))
    try:
        achievement_check_job = root.after(delay_ms, _run_scheduled_achievement_check)
    except Exception:
        check_achievements()
        last_achievement_check_ts = time.perf_counter()


def _flush_cookie_counter_fast():
    global cookie_counter_fast_job, last_cookie_counter_fast_refresh_ts
    cookie_counter_fast_job = None
    try:
        stats_cookies_var.set(f"{format_cookies(clicks)} cookies")
        last_cookie_counter_fast_refresh_ts = time.perf_counter()
    except Exception:
        pass


def _update_cookie_counter_fast():
    global cookie_counter_fast_job
    now = time.perf_counter()
    elapsed = now - float(last_cookie_counter_fast_refresh_ts)
    if elapsed >= COOKIE_COUNTER_FAST_MIN_INTERVAL_SEC:
        if cookie_counter_fast_job is not None:
            try:
                root.after_cancel(cookie_counter_fast_job)
            except Exception:
                pass
            cookie_counter_fast_job = None
        _flush_cookie_counter_fast()
        return

    if cookie_counter_fast_job is not None:
        return
    delay_ms = max(1, int((COOKIE_COUNTER_FAST_MIN_INTERVAL_SEC - elapsed) * 1000))
    try:
        cookie_counter_fast_job = root.after(delay_ms, _flush_cookie_counter_fast)
    except Exception:
        cookie_counter_fast_job = None


def _trim_recent_click_samples(now_ts=None):
    click_rate_tracker.trim(now_ts)


def _record_click_sample(now_ts=None):
    click_rate_tracker.record(now_ts)


def get_recent_click_rate():
    return click_rate_tracker.rate()


def get_cookie_gain_event_multiplier():
    multiplier = 1.0
    if is_nagyapa_blessing_active():
        multiplier *= NAGYAPA_BLESSING_GAIN_MULTIPLIER
    return multiplier


def get_expected_click_cookie_gain():
    base_click = float(get_effective_click_value())
    crit_chance = max(0.0, min(1.0, float(get_crit_chance())))
    crit_multiplier = max(1.0, float(get_crit_multiplier()))
    expected_crit_factor = 1.0 + (crit_chance * (crit_multiplier - 1.0))
    return max(1.0, base_click * expected_crit_factor * get_cookie_gain_event_multiplier())


def get_hand_cps():
    return max(0.0, get_recent_click_rate() * get_expected_click_cookie_gain())


def get_dynamic_vfx_quality():
    cps = get_recent_click_rate()
    if cps >= 24.0:
        quality = 0.26
    elif cps >= 18.0:
        quality = 0.38
    elif cps >= 14.0:
        quality = 0.52
    elif cps >= 9.0:
        quality = 0.72
    else:
        quality = 1.0

    particle_load = len(effects_particles) / float(max(1, MAX_EFFECT_PARTICLES))
    text_load = len(floating_text_effects) / float(max(1, MAX_FLOATING_TEXTS))
    load = max(particle_load, text_load)
    if load >= 0.95:
        quality *= 0.78
    if load >= 1.10:
        quality *= 0.62
    return max(0.20, min(1.0, quality))


def _floating_text_min_interval(click_rate):
    if click_rate >= 22.0:
        return 0.18
    if click_rate >= 16.0:
        return 0.14
    if click_rate >= 10.0:
        return 0.09
    return 0.0


def _burst_min_interval(click_rate, is_crit):
    if is_crit:
        return 0.06 if click_rate >= 14.0 else 0.03
    if click_rate >= 18.0:
        return 0.22
    if click_rate >= 12.0:
        return 0.12
    if click_rate >= 8.0:
        return 0.06
    return 0.0


def _squish_min_interval(click_rate):
    if click_rate >= 20.0:
        return 0.20
    if click_rate >= 14.0:
        return 0.12
    if click_rate >= 8.0:
        return 0.07
    return 0.0


def _run_pending_floating_text_flush():
    global pending_floating_text_flush_job
    pending_floating_text_flush_job = None
    _flush_pending_floating_text(force=True)


def _schedule_pending_floating_text_flush(delay_sec):
    global pending_floating_text_flush_job
    if effects_canvas is None or not effects_canvas.winfo_exists():
        return
    delay_ms = max(1, int(float(delay_sec) * 1000))
    if pending_floating_text_flush_job is not None:
        return
    try:
        pending_floating_text_flush_job = root.after(delay_ms, _run_pending_floating_text_flush)
    except Exception:
        pending_floating_text_flush_job = None


def _flush_pending_floating_text(force=False):
    global pending_floating_cookie_gain, pending_floating_cookie_crit, pending_floating_origin
    global pending_floating_side_hint, last_floating_text_spawn_ts, pending_floating_text_flush_job
    gain = int(pending_floating_cookie_gain)
    if gain <= 0:
        return False
    now = time.perf_counter()
    rate = get_recent_click_rate()
    min_interval = _floating_text_min_interval(rate)
    elapsed = now - float(last_floating_text_spawn_ts)
    if not bool(force) and elapsed < min_interval:
        _schedule_pending_floating_text_flush(max(0.01, min_interval - elapsed))
        return False
    if pending_floating_text_flush_job is not None:
        try:
            root.after_cancel(pending_floating_text_flush_job)
        except Exception:
            pass
        pending_floating_text_flush_job = None
    try:
        spawn_floating_cookie_text(
            gain,
            is_crit=bool(pending_floating_cookie_crit),
            origin=pending_floating_origin,
            side_hint=pending_floating_side_hint,
        )
    except Exception:
        return False
    pending_floating_cookie_gain = 0
    pending_floating_cookie_crit = False
    pending_floating_origin = None
    pending_floating_side_hint = 1
    last_floating_text_spawn_ts = now
    return True


def _queue_click_feedback(cookie_gain, is_crit, origin, side_hint, vfx_quality):
    global pending_floating_cookie_gain, pending_floating_cookie_crit, pending_floating_origin
    global pending_floating_side_hint, last_click_burst_spawn_ts, last_cookie_squish_spawn_ts
    now = time.perf_counter()
    click_rate = get_recent_click_rate()

    pending_floating_cookie_gain += max(1, int(cookie_gain))
    pending_floating_cookie_crit = bool(pending_floating_cookie_crit or is_crit)
    pending_floating_origin = origin
    pending_floating_side_hint = int(-1 if side_hint is not None and side_hint < 0 else 1)
    _flush_pending_floating_text(force=bool(is_crit))

    burst_interval = _burst_min_interval(click_rate, bool(is_crit))
    can_spawn_burst = (now - float(last_click_burst_spawn_ts)) >= burst_interval
    if can_spawn_burst and (bool(is_crit) or float(vfx_quality) >= 0.45):
        spawn_click_burst(is_crit=bool(is_crit), origin=origin)
        last_click_burst_spawn_ts = now

    squish_interval = _squish_min_interval(click_rate)
    can_spawn_squish = (now - float(last_cookie_squish_spawn_ts)) >= squish_interval
    if can_spawn_squish and (float(vfx_quality) >= 0.55 or random.random() < 0.35):
        play_cookie_squish(origin=origin)
        last_cookie_squish_spawn_ts = now


def _run_click_ui_refresh():
    global click_ui_refresh_job, last_click_ui_refresh_ts, last_click_panel_refresh_ts
    click_ui_refresh_job = None
    now = time.perf_counter()
    force_panel = (now - last_click_panel_refresh_ts) >= CLICK_UI_PANEL_REFRESH_MIN_INTERVAL_SEC
    update_display(force_panel_refresh=force_panel, include_timed_logic=False)
    last_click_ui_refresh_ts = now
    if force_panel:
        last_click_panel_refresh_ts = now


def schedule_click_ui_refresh():
    global click_ui_refresh_job
    click_rate = get_recent_click_rate()
    refresh_interval = CLICK_UI_REFRESH_MIN_INTERVAL_SEC
    if click_rate >= 18.0:
        refresh_interval = max(refresh_interval, 0.08)
    elif click_rate >= 12.0:
        refresh_interval = max(refresh_interval, 0.065)
    now = time.perf_counter()
    elapsed = now - last_click_ui_refresh_ts
    if elapsed >= refresh_interval:
        if click_ui_refresh_job is not None:
            try:
                root.after_cancel(click_ui_refresh_job)
            except Exception:
                pass
            click_ui_refresh_job = None
        _run_click_ui_refresh()
        return
    if click_ui_refresh_job is not None:
        return
    delay_ms = max(1, int((refresh_interval - elapsed) * 1000))
    try:
        click_ui_refresh_job = root.after(delay_ms, _run_click_ui_refresh)
    except Exception:
        click_ui_refresh_job = None


def _parse_iso_date(raw_value):
    value = str(raw_value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except Exception:
        return None


def _resolve_daily_reward_streak(last_claim_iso, current_streak, today_date=None):
    today_value = today_date if isinstance(today_date, date) else date.today()
    try:
        streak = max(0, int(current_streak))
    except Exception:
        streak = 0
    last_claim_date = _parse_iso_date(last_claim_iso)

    if last_claim_date is None:
        return {"claim_due": True, "next_streak": 1, "reset": False}

    if last_claim_date >= today_value:
        return {"claim_due": False, "next_streak": max(1, streak), "reset": False}

    if last_claim_date == (today_value - timedelta(days=1)):
        return {"claim_due": True, "next_streak": max(1, streak) + 1, "reset": False}

    return {"claim_due": True, "next_streak": 1, "reset": streak > 1}


def calculate_daily_reward_minutes(streak_day):
    try:
        day_index = max(1, int(streak_day))
    except Exception:
        day_index = 1
    scaled = DAILY_REWARD_BASE_MINUTES + (DAILY_REWARD_MINUTES_STEP * float(day_index - 1))
    return max(DAILY_REWARD_BASE_MINUTES, min(DAILY_REWARD_MAX_MINUTES, scaled))


def calculate_daily_reward_cookies(current_cps, streak_day):
    try:
        cps_value = max(0.0, float(current_cps))
    except Exception:
        cps_value = 0.0
    minutes = calculate_daily_reward_minutes(streak_day)
    payout = int(cps_value * 60.0 * minutes)
    return max(int(DAILY_REWARD_MIN_COOKIES), payout)


def _apply_daily_reward_if_due(parent=None):
    global daily_reward_streak_days, daily_reward_last_claim_date

    streak_info = _resolve_daily_reward_streak(daily_reward_last_claim_date, daily_reward_streak_days)
    if not bool(streak_info.get("claim_due", False)):
        return False

    streak_day = max(1, int(streak_info.get("next_streak", 1)))
    minutes = calculate_daily_reward_minutes(streak_day)
    cps_now = max(0.0, float(get_cps()))
    reward = calculate_daily_reward_cookies(cps_now, streak_day)
    granted = int(add_cookies(reward, apply_event_multiplier=False))

    daily_reward_streak_days = streak_day
    daily_reward_last_claim_date = date.today().isoformat()

    update_display(force_panel_refresh=True)
    schedule_save(600)

    reset_note = (
        "A sorozat újraindult, mert kimaradt egy nap."
        if bool(streak_info.get("reset", False))
        else "Holnap még nagyobb jutalom vár."
    )
    show_themed_info(
        title="Napi jutalom",
        message=(
            f"{streak_day}. napi belépési jutalom jóváírva.\n\n"
            f"Jutalom: +{format_cookies(granted)} süti\n"
            f"Számítás: {minutes:.1f} percnyi jelenlegi CPS\n\n"
            f"{reset_note}"
        ),
        parent=parent,
        ok_text="Rendben",
        icon="🎁",
        accent="#16a34a",
    )
    notify(f"Napi jutalom: +{format_cookies(granted)} süti (nap {streak_day}).")
    return True


def run_daily_reward_startup_check():
    global daily_reward_startup_check_ran
    if daily_reward_startup_check_ran:
        return

    # Avoid stacking dialogs during an active startup updater flow.
    if auto_update_check_in_progress or auto_update_download_in_progress:
        try:
            root.after(1400, run_daily_reward_startup_check)
        except Exception:
            pass
        return

    daily_reward_startup_check_ran = True
    try:
        _apply_daily_reward_if_due(parent=root)
    except Exception as exc:
        logger.warning("Daily reward check failed: %s", exc)


def _build_save_payload(timestamp=None):
    sync_legacy_economy_fields()
    _sync_shared_cosmetics_across_dimension_profiles()
    _normalize_chrono_shop_state()
    _ensure_playfab_custom_id()
    save_ts = float(timestamp) if timestamp is not None else time.time()
    dimensions_block = _build_dimensions_save_block()
    return {
        "save_version": 2,
        "economy_state": economy_state.to_dict(),
        "dimensions": dimensions_block,
        "economy_flags": {
            "time_lab_purchase_count": int(max(0, time_lab_purchase_count)),
            "time_lab_ownership_confirmed": bool(time_lab_ownership_confirmed),
            "reactor_split_migrated": bool(reactor_split_migration_done),
        },
        "clicks": clicks,
        "click_multiplier": click_multiplier,
        "upgrade_cost": upgrade_cost,
        "crit_chance_level": crit_chance_level,
        "crit_power_level": crit_power_level,
        "xp_boost_level": xp_boost_level,
        "lifetime_cookies": int(economy_state.lifetime_cookies),
        "prestige_points": int(economy_state.prestige_points),
        "prestige_resets": int(economy_state.prestige_resets),
        "backpack": {k: list(v) for k, v in backpack.items()},
        "secret_song_revealed": bool(_secret_song_is_revealed()),
        "current_song": current_song,
        "starter_playlist_active": bool(starter_playlist_active),
        "current_skin": current_skin,
        "current_background": current_background,
        "unlocked_achievements": list(unlocked_achievements),
        "claimed_prestige_milestones": sorted(list(claimed_prestige_milestones)),
        "level": level,
        "current_xp": current_xp,
        "xp_for_next_level": xp_for_next_level,
        "offline_level": int(round(get_cps())),
        "offline_upgrade_purchased": bool(get_cps() > 0),
        "volume_percent": volume_percent,
        "sfx_volume_percent": sfx_volume_percent,
        "buy_mode": _normalize_buy_mode(buy_mode),
        "pinned_purchase_keys": sorted(list(pinned_purchase_keys)),
        "effects_enabled": bool(effects_enabled),
        "sfx_enabled": bool(sfx_enabled),
        "compact_ui_enabled": bool(compact_ui_enabled),
        "shop_sidebar_collapsed": bool(shop_sidebar_collapsed),
        "random_events": {
            "crit_frenzy_until_ts": float(crit_frenzy_until_ts),
            "festival_until_ts": float(festival_until_ts),
            "nagyapa_blessing_until_ts": float(nagyapa_blessing_until_ts),
            "xp_frenzy_until_ts": float(xp_frenzy_until_ts),
            "bad_luck_purchases_remaining": int(bad_luck_purchases_remaining),
            "level_click_burst_until_ts": float(level_click_burst_until_ts),
            "level_cps_burst_until_ts": float(level_cps_burst_until_ts),
            "rift_overdrive_until_ts": float(rift_overdrive_until_ts),
        },
        "paradox_progress": {
            "chrono_shards": int(max(0, chrono_shards)),
            "chrono_shop_levels": {
                str(k): int(max(0, v))
                for k, v in (chrono_shop_levels.items() if isinstance(chrono_shop_levels, dict) else [])
            },
        },
        "click_power": {
            "momentum_value": float(momentum_value),
        },
        "playfab": {
            "display_name": str(playfab_display_name or ""),
            "custom_id": str(playfab_custom_id or ""),
            "last_submitted_score": int(playfab_last_submitted_score),
            "last_submitted_score_hi": int(playfab_last_submitted_score_hi),
            "last_submitted_score_lo": int(playfab_last_submitted_score_lo),
            "last_submitted_cps": int(playfab_last_submitted_cps),
            "last_submitted_level": int(playfab_last_submitted_level),
            "last_submitted_prestige": int(playfab_last_submitted_prestige),
            "last_submitted_achievements": int(playfab_last_submitted_achievements),
            "last_submitted_playtime": int(playfab_last_submitted_playtime),
            "first_billion_state": dict(playfab_first_billion_state),
            "first_billion_announced_id": str(playfab_first_billion_announced_id or ""),
            "first_billion_source": str(playfab_first_billion_source or "local"),
            "first_billion_last_error": str(playfab_first_billion_last_error or ""),
        },
        "daily_reward": {
            "streak_days": int(max(0, daily_reward_streak_days)),
            "last_claim_date": str(daily_reward_last_claim_date or ""),
        },
        "total_playtime_seconds": float(_get_total_playtime_seconds()),
        "last_saved_ts": save_ts,
    }


def _atomic_write_json(path, payload):
    atomic_write_json(path, payload)


def _load_save_payload_with_recovery():
    return load_json_with_recovery(
        SAVE_FILE,
        SAVE_BACKUP_FILE,
        archive_prefix=SAVE_CORRUPT_ARCHIVE_PREFIX,
    )


def _normalize_loaded_backpack(raw_backpack):
    return _normalize_loaded_backpack_state(
        raw_backpack,
        songs=SONGS,
        skins=SKINS,
        backgrounds=BACKGROUNDS,
        default_skin="cookie",
        default_background="white",
    )


def _available_default_free_song_keys():
    return [song_key for song_key in DEFAULT_FREE_SONG_KEYS if song_key in SONGS]


def _available_free_song_keys_for_dimension(dimension_id=None):
    dim_id = str(dimension_id or DEFAULT_DIMENSION_ID).strip().lower()
    ordered_keys = list(_available_default_free_song_keys())
    if dim_id == CHRONO_RIFT_ID and _is_chrono_rift_unlocked():
        for paradox_key in PARADOX_DEFAULT_FREE_SONG_KEYS:
            if paradox_key in SONGS and paradox_key not in ordered_keys:
                ordered_keys.insert(0, paradox_key)
    return ordered_keys


def _song_effective_base_price(song_key, base_price=None, dimension_id=None):
    song_key_norm = str(song_key or "").strip()
    dim_id = str(dimension_id if dimension_id is not None else _active_dimension_id()).strip().lower()
    if song_key_norm in _available_free_song_keys_for_dimension(dim_id):
        return 0
    raw_price = base_price
    if raw_price is None:
        raw_price = (SONGS.get(song_key_norm) or {}).get("price", 0)
    try:
        return max(0, int(raw_price))
    except Exception:
        return 0


def _dimension_locked_song_keys(dimension_id=None):
    dim_id = str(dimension_id or DEFAULT_DIMENSION_ID).strip().lower()
    if dim_id == CHRONO_RIFT_ID and _is_chrono_rift_unlocked():
        return set()
    return {
        str(song_key).strip()
        for song_key in PARADOX_DEFAULT_FREE_SONG_KEYS
        if str(song_key).strip() in SONGS
    }


def _secret_song_is_revealed():
    if bool(secret_song_revealed):
        return True
    if not isinstance(backpack, dict):
        return False
    songs_owned = backpack.get("songs", set())
    if not isinstance(songs_owned, set):
        return False
    return SECRET_SONG_KEY in songs_owned


def _visible_song_items():
    active_dimension_id = _active_dimension_id()
    hidden_keys = _dimension_locked_song_keys(active_dimension_id)
    visible_items = [
        (song_key, song_data)
        for song_key, song_data in SONGS.items()
        if song_key not in hidden_keys
    ]
    if SECRET_SONG_KEY not in SONGS or _secret_song_is_revealed():
        return visible_items
    return [(song_key, song_data) for song_key, song_data in visible_items if song_key != SECRET_SONG_KEY]


def _secret_song_roll_chance():
    if COOKIE_DEBUG:
        return max(0.0, min(1.0, float(SECRET_SONG_APPEAR_CHANCE_DEBUG)))
    return max(0.0, min(1.0, float(SECRET_SONG_APPEAR_CHANCE)))


def _maybe_reveal_secret_song(rng=None):
    global secret_song_revealed
    if SECRET_SONG_KEY not in SONGS or _secret_song_is_revealed():
        return False
    roll_fn = rng if callable(rng) else random.random
    try:
        roll = float(roll_fn())
    except Exception:
        return False
    if roll >= _secret_song_roll_chance():
        return False
    secret_song_revealed = True
    return True


def _ensure_default_free_songs_owned(dimension_id=None):
    if not isinstance(backpack, dict):
        return
    songs_owned = backpack.get("songs")
    if not isinstance(songs_owned, set):
        return
    for locked_song in _dimension_locked_song_keys(dimension_id):
        # Keep ownership global; usage/visibility restrictions are enforced separately.
        if locked_song in songs_owned:
            pass
    for song_key in _available_free_song_keys_for_dimension(dimension_id):
        songs_owned.add(song_key)


def _cancel_music_playlist_job():
    global music_playlist_job
    if music_playlist_job is None:
        return
    try:
        root.after_cancel(music_playlist_job)
    except Exception:
        pass
    music_playlist_job = None


def _starter_playlist_sequence():
    active_dimension_id = _active_dimension_id()
    songs_owned = backpack.get("songs", set()) if isinstance(backpack, dict) else set()
    sequence = []
    for song_key in _available_free_song_keys_for_dimension(active_dimension_id):
        if song_key in songs_owned:
            music_path = os.path.join(SONGS_DIR, f"{song_key}.mp3")
            if os.path.exists(music_path):
                sequence.append(song_key)
    return sequence


def _schedule_music_playlist_poll():
    global music_playlist_job
    if not AUDIO_AVAILABLE or not starter_playlist_active:
        return
    if music_playlist_job is not None:
        return
    try:
        music_playlist_job = root.after(STARTER_PLAYLIST_POLL_MS, _music_playlist_tick)
    except Exception:
        music_playlist_job = None


def _apply_default_starter_playlist_state():
    global starter_playlist_active, current_song
    active_dimension_id = _active_dimension_id()
    _ensure_default_free_songs_owned(dimension_id=active_dimension_id)
    sequence = _starter_playlist_sequence()
    if len(sequence) >= 2:
        starter_playlist_active = True
        if current_song not in sequence:
            current_song = sequence[0]
    elif sequence:
        starter_playlist_active = False
        if not current_song:
            current_song = sequence[0]
    else:
        starter_playlist_active = False
        current_song = None


def _music_playlist_tick():
    global music_playlist_job
    music_playlist_job = None
    if not AUDIO_AVAILABLE or not starter_playlist_active:
        return

    try:
        busy = bool(pygame.mixer.music.get_busy())
    except Exception:
        busy = False

    if not busy:
        sequence = _starter_playlist_sequence()
        if not sequence:
            return
        if current_song in sequence:
            next_index = (sequence.index(current_song) + 1) % len(sequence)
            next_song = sequence[next_index]
        else:
            next_song = sequence[0]
        play_song(next_song, silent=True, persist=False, loop=False, keep_playlist=True)

    _schedule_music_playlist_poll()


def _start_music_from_current_state(force=False):
    if not AUDIO_AVAILABLE:
        return

    if starter_playlist_active:
        sequence = _starter_playlist_sequence()
        if len(sequence) >= 2:
            target_song = current_song if current_song in sequence else sequence[0]
            if target_song is not None:
                try:
                    already_busy = bool(pygame.mixer.music.get_busy())
                except Exception:
                    already_busy = False
                if force or not already_busy or current_song != target_song:
                    play_song(target_song, silent=True, persist=False, loop=False, keep_playlist=True)
                _schedule_music_playlist_poll()
                return

    _cancel_music_playlist_job()
    if not current_song:
        return
    try:
        already_busy = bool(pygame.mixer.music.get_busy())
    except Exception:
        already_busy = False
    if force or not already_busy:
        play_song(current_song, silent=True, persist=False, loop=True, keep_playlist=False)


def _migrate_reactor_split_from_legacy_payload(save_payload):
    """Restore reactor count from old saves where reactors were stored under time_lab."""
    global reactor_split_migration_done
    if reactor_split_migration_done:
        return False

    changed = False
    raw_buildings = {}
    if isinstance(save_payload, dict):
        raw_economy_state = save_payload.get("economy_state", {})
        if isinstance(raw_economy_state, dict):
            raw_candidate = raw_economy_state.get("buildings", {})
            if isinstance(raw_candidate, dict):
                raw_buildings = raw_candidate
        if not raw_buildings:
            raw_candidate = save_payload.get("buildings", {})
            if isinstance(raw_candidate, dict):
                raw_buildings = raw_candidate

    has_reactor_entry = "reactor" in raw_buildings
    has_time_lab_entry = "time_lab" in raw_buildings
    if has_time_lab_entry and not has_reactor_entry:
        try:
            legacy_reactor_owned = max(0, int(raw_buildings.get("time_lab", 0)))
        except Exception:
            legacy_reactor_owned = 0
        current_reactor_owned = int(max(0, economy_state.buildings.get("reactor", 0)))
        if legacy_reactor_owned > current_reactor_owned:
            economy_state.buildings["reactor"] = legacy_reactor_owned
            notify(
                f"Legacy migration complete: restored {legacy_reactor_owned} "
                f"Nuclear Cookie Reactor{'s' if legacy_reactor_owned != 1 else ''}."
            )
            changed = True

    reactor_split_migration_done = True
    changed = True
    return changed


def _resolve_legacy_time_lab_ownership():
    """Resolve old saves where Time Lab could be granted without purchase."""
    global time_lab_purchase_count, time_lab_ownership_confirmed

    changed = False
    owned = int(max(0, economy_state.buildings.get("time_lab", 0)))
    purchase_count = int(max(0, time_lab_purchase_count))
    confirmed = bool(time_lab_ownership_confirmed)

    if owned <= 0:
        if purchase_count != 0:
            time_lab_purchase_count = 0
            changed = True
        if not confirmed:
            time_lab_ownership_confirmed = True
            changed = True
        return changed

    if confirmed:
        return changed

    if purchase_count > 0:
        time_lab_ownership_confirmed = True
        return True

    # Legacy saves with unconfirmed free Time Lab ownership are auto-converted.
    removed = min(owned, 1)
    if removed > 0:
        economy_state.buildings["time_lab"] = int(max(0, owned - removed))
        economy_state.buildings["portal"] = int(max(0, economy_state.buildings.get("portal", 0))) + removed
        notify("Legacy free Time Lab converted to +1 Portal.")
    time_lab_purchase_count = max(0, purchase_count - removed)
    time_lab_ownership_confirmed = True
    return True


def save_game():
    """Save current game state to disk (JSON)."""
    global playfab_local_last_saved_ts, save_backup_last_ts
    try:
        data = _build_save_payload()
        _atomic_write_json(SAVE_FILE, data)

        now_ts = time.time()
        should_refresh_backup = (
            not os.path.exists(SAVE_BACKUP_FILE)
            or (now_ts - float(save_backup_last_ts)) >= SAVE_BACKUP_MIN_INTERVAL_SEC
        )
        if should_refresh_backup:
            try:
                _atomic_write_json(SAVE_BACKUP_FILE, data)
                save_backup_last_ts = now_ts
            except Exception as backup_exc:
                logger.warning("Could not update save backup: %s", backup_exc)
        try:
            playfab_local_last_saved_ts = float(data.get("last_saved_ts", playfab_local_last_saved_ts))
        except Exception:
            pass
        _set_save_status("saved")
    except Exception as e:
        _set_save_status("error", str(e))
        logger.warning("Could not save game: %s", e)

def load_game():
    """Load game state from disk if available."""
    global backpack, current_song, current_skin, current_background
    global secret_song_revealed
    global unlocked_achievements, claimed_prestige_milestones
    global completed_quests, active_quests, quest_completion_counts
    global level, current_xp, xp_for_next_level
    global xp_display_progress_ratio, xp_display_level, xp_bar_anim_job
    global xp_last_target_progress_ratio, xp_gain_burst_until_ts, xp_gain_burst_strength
    global xp_gain_burst_from_ratio, xp_gain_burst_to_ratio
    global xp_gain_indicator_strength, xp_gain_indicator_center_ratio, xp_gain_indicator_last_ts
    global cookie_photo, volume_percent, sfx_volume_percent, sfx_enabled
    global economy_state, passive_cps_buffer, effects_enabled
    global compact_ui_enabled, compact_activity_expanded, shop_sidebar_collapsed
    global crit_frenzy_until_ts, festival_until_ts, nagyapa_blessing_until_ts, xp_frenzy_until_ts
    global bad_luck_purchases_remaining, level_click_burst_until_ts, level_cps_burst_until_ts, rift_overdrive_until_ts
    global chrono_shards, chrono_shop_levels
    global rift_event_next_due_ts, rift_event_modal_open
    global momentum_value, momentum_last_update_ts, momentum_last_click_ts
    global playfab_title_id, playfab_stat_name, playfab_leaderboard_name, playfab_display_name
    global playfab_custom_id, playfab_last_submitted_score
    global playfab_last_submitted_score_hi, playfab_last_submitted_score_lo
    global playfab_last_submitted_cps, playfab_last_submitted_level, playfab_last_submitted_prestige
    global playfab_last_submitted_achievements
    global playfab_last_submitted_playtime
    global playfab_first_billion_state, playfab_first_billion_announced_id
    global playfab_first_billion_source, playfab_first_billion_last_error
    global playfab_local_last_saved_ts
    global buy_mode, pinned_purchase_keys
    global save_status_last_success_ts, save_status_state
    global offline_summary_pending
    global starter_playlist_active
    global daily_reward_streak_days, daily_reward_last_claim_date
    global time_lab_purchase_count, time_lab_ownership_confirmed, reactor_split_migration_done
    global dimensions_state, dimension_profiles, dimension_entered_ids
    try:
        metadata_changed = False
        _cancel_rift_event_schedule()
        data = _load_save_payload_with_recovery()
        if not isinstance(data, dict):
            _set_playtime_base_seconds(0.0)
            _set_dimensions_state(None)
            chrono_shards = 0
            chrono_shop_levels = {}
            compact_ui_enabled = False
            compact_activity_expanded = False
            shop_sidebar_collapsed = False
            rift_overdrive_until_ts = 0.0
            rift_event_next_due_ts = 0.0
            rift_event_modal_open = False
            _sanitize_paradox_progress_state()
            time_lab_purchase_count = 0
            time_lab_ownership_confirmed = True
            reactor_split_migration_done = False
            dimension_profiles = {DEFAULT_DIMENSION_ID: _capture_active_dimension_profile_payload()}
            dimension_entered_ids = {DEFAULT_DIMENSION_ID}
            _apply_default_starter_playlist_state()
            _start_music_from_current_state(force=True)
            xp_display_level = int(max(1, int(level)))
            xp_display_progress_ratio = _target_xp_progress_ratio()
            xp_last_target_progress_ratio = float(xp_display_progress_ratio)
            xp_gain_burst_until_ts = 0.0
            xp_gain_burst_strength = 0.0
            xp_gain_burst_from_ratio = float(xp_display_progress_ratio)
            xp_gain_burst_to_ratio = float(xp_display_progress_ratio)
            xp_gain_indicator_strength = 0.0
            xp_gain_indicator_center_ratio = float(xp_display_progress_ratio)
            xp_gain_indicator_last_ts = 0.0
            try:
                if xp_bar_anim_job is not None:
                    root.after_cancel(xp_bar_anim_job)
            except Exception:
                pass
            xp_bar_anim_job = None
            return

        economy_state = _load_economy_state_from_payload(
            data,
            economy_engine=economy_engine,
            player_state_cls=PlayerEconomyState,
        )
        _set_dimensions_state(_resolve_dimensions_state(data))
        _enforce_dimension_state_invariants()
        sync_legacy_economy_fields()

        flags_state = data.get("economy_flags", {})
        if not isinstance(flags_state, dict):
            flags_state = {}
        try:
            time_lab_purchase_count = max(
                0,
                int(
                    flags_state.get(
                        "time_lab_purchase_count",
                        data.get("time_lab_purchase_count", 0),
                    )
                ),
            )
        except Exception:
            time_lab_purchase_count = 0
        time_lab_ownership_confirmed = bool(
            flags_state.get("time_lab_ownership_confirmed", time_lab_purchase_count > 0)
        )
        reactor_split_migration_done = bool(flags_state.get("reactor_split_migrated", False))

        try:
            volume_percent = max(0.0, min(100.0, float(data.get("volume_percent", volume_percent))))
        except Exception:
            volume_percent = 70.0
        try:
            sfx_volume_percent = max(0.0, min(100.0, float(data.get("sfx_volume_percent", sfx_volume_percent))))
        except Exception:
            sfx_volume_percent = 80.0
        buy_mode = _normalize_buy_mode(data.get("buy_mode", buy_mode))
        pinned_purchase_keys = _normalize_pinned_purchase_keys(data.get("pinned_purchase_keys", []))
        _set_buy_mode_status_text(buy_mode)
        change_volume(volume_percent)
        effects_enabled = bool(data.get("effects_enabled", effects_enabled))
        sfx_enabled = bool(data.get("sfx_enabled", sfx_enabled))
        compact_ui_enabled = bool(data.get("compact_ui_enabled", compact_ui_enabled))
        compact_activity_expanded = False
        shop_sidebar_collapsed = bool(data.get("shop_sidebar_collapsed", shop_sidebar_collapsed))
        apply_sfx_volume()

        events_state = data.get("random_events", {})
        try:
            crit_frenzy_until_ts = float(
                events_state.get("crit_frenzy_until_ts", data.get("crit_frenzy_until_ts", 0.0))
            )
        except Exception:
            crit_frenzy_until_ts = 0.0
        try:
            festival_until_ts = float(
                events_state.get("festival_until_ts", data.get("festival_until_ts", 0.0))
            )
        except Exception:
            festival_until_ts = 0.0
        try:
            nagyapa_blessing_until_ts = float(
                events_state.get(
                    "nagyapa_blessing_until_ts",
                    data.get("nagyapa_blessing_until_ts", 0.0),
                )
            )
        except Exception:
            nagyapa_blessing_until_ts = 0.0
        try:
            xp_frenzy_until_ts = float(
                events_state.get(
                    "xp_frenzy_until_ts",
                    data.get("xp_frenzy_until_ts", 0.0),
                )
            )
        except Exception:
            xp_frenzy_until_ts = 0.0
        try:
            bad_luck_purchases_remaining = int(
                events_state.get(
                    "bad_luck_purchases_remaining",
                    data.get("bad_luck_purchases_remaining", 0),
                )
            )
        except Exception:
            bad_luck_purchases_remaining = 0
        try:
            level_click_burst_until_ts = float(
                events_state.get(
                    "level_click_burst_until_ts",
                    data.get("level_click_burst_until_ts", 0.0),
                )
            )
        except Exception:
            level_click_burst_until_ts = 0.0
        try:
            level_cps_burst_until_ts = float(
                events_state.get(
                    "level_cps_burst_until_ts",
                    data.get("level_cps_burst_until_ts", 0.0),
                )
            )
        except Exception:
            level_cps_burst_until_ts = 0.0
        try:
            rift_overdrive_until_ts = float(
                events_state.get(
                    "rift_overdrive_until_ts",
                    data.get("rift_overdrive_until_ts", 0.0),
                )
            )
        except Exception:
            rift_overdrive_until_ts = 0.0
        bad_luck_purchases_remaining = max(0, bad_luck_purchases_remaining)
        rift_event_next_due_ts = 0.0
        rift_event_modal_open = False
        process_timed_random_events(notify_expired=False)

        paradox_block = data.get("paradox_progress", {})
        if not isinstance(paradox_block, dict):
            paradox_block = {}
        try:
            chrono_shards = max(
                0,
                int(
                    paradox_block.get(
                        "chrono_shards",
                        data.get("chrono_shards", chrono_shards),
                    )
                ),
            )
        except Exception:
            chrono_shards = 0
        raw_chrono_levels = paradox_block.get("chrono_shop_levels", data.get("chrono_shop_levels", {}))
        if not isinstance(raw_chrono_levels, dict):
            raw_chrono_levels = {}
        chrono_shop_levels = {}
        for k, v in raw_chrono_levels.items():
            try:
                chrono_shop_levels[str(k)] = max(0, int(v))
            except Exception:
                chrono_shop_levels[str(k)] = 0
        _sanitize_paradox_progress_state()

        click_power_state = data.get("click_power", {})
        try:
            momentum_value = float(
                click_power_state.get("momentum_value", data.get("momentum_value", 0.0))
            )
        except Exception:
            momentum_value = 0.0
        momentum_value = max(0.0, min(MOMENTUM_MAX, momentum_value))
        now_ts = time.time()
        momentum_last_update_ts = now_ts
        momentum_last_click_ts = now_ts

        playfab_data = data.get("playfab", {})
        playfab_title_id = PLAYFAB_FIXED_TITLE_ID
        playfab_stat_name = PLAYFAB_FIXED_STAT_NAME
        playfab_leaderboard_name = PLAYFAB_FIXED_LEADERBOARD_NAME
        try:
            playfab_display_name = _sanitize_playfab_display_name(
                playfab_data.get("display_name", data.get("playfab_display_name", playfab_display_name))
            )
        except Exception:
            playfab_display_name = ""
        try:
            playfab_custom_id = str(
                playfab_data.get("custom_id", data.get("playfab_custom_id", playfab_custom_id))
            ).strip()
        except Exception:
            playfab_custom_id = ""
        try:
            playfab_last_submitted_score = int(
                playfab_data.get(
                    "last_submitted_score",
                    data.get("playfab_last_submitted_score", playfab_last_submitted_score),
                )
            )
        except Exception:
            playfab_last_submitted_score = 0
        playfab_last_submitted_score = max(0, playfab_last_submitted_score)
        try:
            playfab_last_submitted_score_hi = int(
                playfab_data.get("last_submitted_score_hi", playfab_last_submitted_score_hi)
            )
        except Exception:
            playfab_last_submitted_score_hi = 0
        try:
            playfab_last_submitted_score_lo = int(
                playfab_data.get("last_submitted_score_lo", playfab_last_submitted_score_lo)
            )
        except Exception:
            playfab_last_submitted_score_lo = 0
        try:
            playfab_last_submitted_cps = int(playfab_data.get("last_submitted_cps", playfab_last_submitted_cps))
        except Exception:
            playfab_last_submitted_cps = 0
        try:
            playfab_last_submitted_level = int(playfab_data.get("last_submitted_level", playfab_last_submitted_level))
        except Exception:
            playfab_last_submitted_level = 0
        try:
            playfab_last_submitted_prestige = int(
                playfab_data.get("last_submitted_prestige", playfab_last_submitted_prestige)
            )
        except Exception:
            playfab_last_submitted_prestige = 0
        try:
            playfab_last_submitted_achievements = int(
                playfab_data.get("last_submitted_achievements", playfab_last_submitted_achievements)
            )
        except Exception:
            playfab_last_submitted_achievements = 0
        try:
            playfab_last_submitted_playtime = int(
                playfab_data.get("last_submitted_playtime", playfab_last_submitted_playtime)
            )
        except Exception:
            playfab_last_submitted_playtime = 0
        playfab_last_submitted_cps = max(0, playfab_last_submitted_cps)
        playfab_last_submitted_level = max(0, playfab_last_submitted_level)
        playfab_last_submitted_prestige = max(0, playfab_last_submitted_prestige)
        playfab_last_submitted_achievements = max(0, playfab_last_submitted_achievements)
        playfab_last_submitted_playtime = max(0, playfab_last_submitted_playtime)
        playfab_last_submitted_score_hi = max(0, playfab_last_submitted_score_hi)
        playfab_last_submitted_score_lo = max(0, playfab_last_submitted_score_lo)

        raw_first_billion_state = playfab_data.get(
            "first_billion_state",
            data.get("playfab_first_billion_state", {}),
        )
        playfab_first_billion_state = _normalize_first_billion_state(raw_first_billion_state)
        playfab_first_billion_announced_id = str(
            playfab_data.get(
                "first_billion_announced_id",
                data.get("playfab_first_billion_announced_id", ""),
            )
            or ""
        ).strip()
        playfab_first_billion_source = str(
            playfab_data.get(
                "first_billion_source",
                data.get("playfab_first_billion_source", playfab_first_billion_source),
            )
            or "local"
        ).strip() or "local"
        playfab_first_billion_last_error = str(
            playfab_data.get(
                "first_billion_last_error",
                data.get("playfab_first_billion_last_error", ""),
            )
            or ""
        ).strip()
        if not bool(playfab_first_billion_state.get("achieved", False)):
            playfab_first_billion_announced_id = ""

        _reset_playfab_session()
        _ensure_playfab_custom_id()

        # Restore backpack sets
        backpack = _normalize_loaded_backpack(data.get("backpack", {}))
        _ensure_default_free_songs_owned(
            dimension_id=str(dimensions_state.get("active_dimension_id", DEFAULT_DIMENSION_ID))
        )
        secret_song_revealed = bool(data.get("secret_song_revealed", False))
        if SECRET_SONG_KEY in backpack.get("songs", set()):
            secret_song_revealed = True

        raw_song = data.get("current_song", current_song)
        current_song = str(raw_song).strip() if raw_song else None
        raw_skin = data.get("current_skin", current_skin)
        current_skin = str(raw_skin).strip() if raw_skin else "cookie"
        raw_background = data.get("current_background", current_background)
        current_background = str(raw_background).strip() if raw_background else "white"

        # Ensure default cookie skin is always available and valid.
        backpack["skins"].add("cookie")
        if not current_skin or current_skin not in backpack["skins"] or current_skin not in SKINS:
            current_skin = "cookie"
        if not current_background or current_background not in backpack["backgrounds"] or current_background not in BACKGROUNDS:
            current_background = "white"
        if current_song and (current_song not in backpack["songs"] or current_song not in SONGS):
            current_song = None
        sequence = _starter_playlist_sequence()
        if "starter_playlist_active" in data:
            starter_playlist_active = bool(data.get("starter_playlist_active", False))
        else:
            starter_playlist_active = bool(current_song in sequence and len(sequence) >= 2)
        if starter_playlist_active and len(sequence) < 2:
            starter_playlist_active = False
        if current_song is None:
            if sequence:
                current_song = sequence[0]
                starter_playlist_active = len(sequence) >= 2
        elif starter_playlist_active and current_song not in sequence and sequence:
            current_song = sequence[0]

        # Seed legacy top-level progression as fallback for saves created
        # before dimensions.profiles existed.
        try:
            level = max(1, int(data.get("level", level)))
        except Exception:
            level = max(1, int(level))
        try:
            xp_for_next_level = max(1, int(data.get("xp_for_next_level", calculate_xp_for_level(level))))
        except Exception:
            xp_for_next_level = max(1, calculate_xp_for_level(level))
        try:
            current_xp = max(0, int(data.get("current_xp", 0)))
        except Exception:
            current_xp = 0
        if current_xp >= xp_for_next_level:
            current_xp = max(0, xp_for_next_level - 1)
        xp_display_level = int(max(1, int(level)))
        xp_display_progress_ratio = _target_xp_progress_ratio()
        xp_last_target_progress_ratio = float(xp_display_progress_ratio)
        xp_gain_burst_until_ts = 0.0
        xp_gain_burst_strength = 0.0
        xp_gain_burst_from_ratio = float(xp_display_progress_ratio)
        xp_gain_burst_to_ratio = float(xp_display_progress_ratio)
        xp_gain_indicator_strength = 0.0
        xp_gain_indicator_center_ratio = float(xp_display_progress_ratio)
        xp_gain_indicator_last_ts = 0.0
        try:
            if xp_bar_anim_job is not None:
                root.after_cancel(xp_bar_anim_job)
        except Exception:
            pass
        xp_bar_anim_job = None

        dimension_profiles = _build_dimension_profiles_from_payload(data)
        _sync_shared_cosmetics_across_dimension_profiles()
        _enforce_dimension_state_invariants()
        active_dimension_id = str(dimensions_state.get("active_dimension_id", DEFAULT_DIMENSION_ID))
        raw_dimensions_block = data.get("dimensions", {}) if isinstance(data.get("dimensions", {}), dict) else {}
        raw_entered_ids = raw_dimensions_block.get(
            "entered_dimension_ids",
            data.get("dimension_entered_ids", []),
        )
        entered_ids = {DEFAULT_DIMENSION_ID}
        if isinstance(raw_entered_ids, (list, tuple, set)):
            for raw_id in raw_entered_ids:
                dim_id = str(raw_id or "").strip().lower()
                if get_dimension_definition(dim_id) is not None:
                    entered_ids.add(dim_id)
        if active_dimension_id and get_dimension_definition(active_dimension_id) is not None:
            entered_ids.add(active_dimension_id)
        dimension_entered_ids = entered_ids
        _apply_dimension_profile_payload(
            dimension_profiles.get(
                active_dimension_id,
                _default_dimension_profile_payload(dimension_id=active_dimension_id),
            ),
            apply_visuals=False,
            dimension_id=active_dimension_id,
        )

        raw_unlocked = data.get("unlocked_achievements", [])
        if not isinstance(raw_unlocked, (list, tuple, set)):
            raw_unlocked = []
        unlocked_achievements = {
            key for key in raw_unlocked
            if key in ACHIEVEMENTS
        }
        metadata_changed = _migrate_reactor_split_from_legacy_payload(data) or metadata_changed
        metadata_changed = _resolve_legacy_time_lab_ownership() or metadata_changed
        raw_claimed_milestones = data.get("claimed_prestige_milestones", [])
        if not isinstance(raw_claimed_milestones, (list, tuple, set)):
            raw_claimed_milestones = []
        claimed_prestige_milestones = {
            str(milestone_id).strip()
            for milestone_id in raw_claimed_milestones
            if str(milestone_id).strip() in PRESTIGE_MILESTONE_IDS
        }
        completed_quests = set()
        active_quests = {}
        quest_completion_counts = {}

        daily_block = data.get("daily_reward", {})
        if not isinstance(daily_block, dict):
            daily_block = {}
        daily_reward_last_claim_date = str(
            daily_block.get(
                "last_claim_date",
                data.get("daily_reward_last_claim_date", daily_reward_last_claim_date),
            )
            or ""
        ).strip()
        try:
            daily_reward_streak_days = max(
                0,
                int(
                    daily_block.get(
                        "streak_days",
                        data.get("daily_reward_streak_days", daily_reward_streak_days),
                    )
                ),
            )
        except Exception:
            daily_reward_streak_days = 0

        _set_playtime_base_seconds(_resolve_total_playtime_seconds(data))

        last_saved_ts = data.get("last_saved_ts", None)
        try:
            playfab_local_last_saved_ts = float(last_saved_ts) if last_saved_ts is not None else 0.0
        except Exception:
            playfab_local_last_saved_ts = 0.0
        if playfab_local_last_saved_ts > 0:
            save_status_last_success_ts = float(playfab_local_last_saved_ts)
            save_status_state = "saved"
        passive_cps_buffer = 0.0
        click_rate_tracker.reset()
        passive_income_accumulator.set_fractional_buffer(0.0)
        passive_income_accumulator.reset()
        try:
            cps = get_cps()
            if last_saved_ts and cps > 0:
                offline_seconds = int(max(0, time.time() - float(last_saved_ts)))
                if offline_seconds > 0:
                    offline_multiplier = float(get_offline_earnings_multiplier())
                    earned = int(offline_seconds * cps * offline_multiplier)
                    if earned > 0:
                        add_cookies(earned)
                        if offline_seconds >= OFFLINE_SUMMARY_MODAL_MIN_SECONDS:
                            offline_summary_pending = {
                                "offline_seconds": int(offline_seconds),
                                "earned": int(earned),
                                "cps": float(cps),
                                "multiplier": float(offline_multiplier),
                            }
                        notify(
                            f"Offline earnings ready: +{format_cookies(earned)} cookies "
                            f"({_format_duration_compact(offline_seconds)} away)."
                        )
        except Exception:
            pass

        # Apply skin image if present
        if current_skin:
            try:
                # Keep already-loaded cookie image (cookie.jpg) for default 'cookie' skin
                if current_skin == "cookie" and cookie_photo is not None:
                    pass
                else:
                    img = load_skin_image(current_skin)
                    if img:
                        cookie_photo = img
            except Exception:
                pass

        # Apply background silently (no message boxes)
        try:
            if current_background:
                apply_background(current_background, silent=True)
        except Exception:
            pass

        _start_music_from_current_state(force=True)
        sync_legacy_economy_fields()
        if not SMOKE_LOOP_MODE:
            schedule_rift_event()
        if metadata_changed:
            save_game()

    except Exception as e:
        logger.warning("Could not load savegame: %s", e)

def autosave():
    if SMOKE_LOOP_MODE:
        return
    try:
        save_game()
    finally:
        # schedule next autosave in 30 seconds
        try:
            root.after(30000, autosave)
        except Exception:
            pass


def _mark_cps_ui_dirty(force_panel=False, sections=UI_DIRTY_SECTION_ECONOMY_LIVE):
    global cps_ui_dirty, cps_ui_dirty_sections, cps_ui_force_panel_refresh, cps_ui_dirty_mark_count
    cps_ui_dirty_mark_count += 1
    safe_sections = int(sections) if sections is not None else int(UI_DIRTY_SECTION_ECONOMY_LIVE)
    if safe_sections <= 0:
        safe_sections = int(UI_DIRTY_SECTION_ECONOMY_LIVE)
    cps_ui_dirty_sections |= safe_sections
    cps_ui_dirty = True
    if force_panel:
        cps_ui_force_panel_refresh = True


def _flush_cps_ui_dirty():
    global cps_ui_dirty, cps_ui_dirty_sections, cps_ui_force_panel_refresh, cps_dirty_flush_count
    global cps_dirty_flush_hit_count, cps_dirty_flush_miss_count
    cps_dirty_flush_count += 1
    if not cps_ui_dirty:
        cps_dirty_flush_miss_count += 1
        return False
    force_panel = bool(cps_ui_force_panel_refresh)
    dirty_sections = int(cps_ui_dirty_sections) if int(cps_ui_dirty_sections) > 0 else int(UI_DIRTY_SECTION_ALL)
    cps_ui_dirty = False
    cps_ui_dirty_sections = 0
    cps_ui_force_panel_refresh = False
    cps_dirty_flush_hit_count += 1
    update_display(force_panel_refresh=force_panel, include_timed_logic=False, dirty_sections=dirty_sections)
    return True


def _run_cps_logic_tick():
    global cps_logic_tick_job, cps_logic_tick_count
    cps_logic_tick_job = None
    cps_logic_tick_count += 1
    events_changed = process_timed_random_events()
    click_power_changed = update_click_power_state()
    schedule_achievement_check()
    if events_changed:
        _mark_cps_ui_dirty(
            force_panel=True,
            sections=(UI_DIRTY_SECTION_ECONOMY_LIVE | UI_DIRTY_SECTION_EVENT_VISUAL | UI_DIRTY_SECTION_BANNER),
        )
    elif click_power_changed:
        _mark_cps_ui_dirty(
            force_panel=False,
            sections=(UI_DIRTY_SECTION_ECONOMY_LIVE | UI_DIRTY_SECTION_EVENT_VISUAL),
        )
    try:
        cps_logic_tick_job = root.after(CPS_LOGIC_TICK_INTERVAL_MS, _run_cps_logic_tick)
    except Exception:
        cps_logic_tick_job = None


def _run_cps_dirty_flush_tick():
    global cps_dirty_flush_job
    cps_dirty_flush_job = None
    try:
        _flush_cps_ui_dirty()
    except Exception:
        pass
    try:
        cps_dirty_flush_job = root.after(CPS_DIRTY_FLUSH_INTERVAL_MS, _run_cps_dirty_flush_tick)
    except Exception:
        cps_dirty_flush_job = None


def _run_cps_status_heartbeat_tick():
    global cps_status_heartbeat_job, cps_status_heartbeat_count
    cps_status_heartbeat_job = None
    cps_status_heartbeat_count += 1
    try:
        refresh_save_status_label()
    except Exception:
        pass
    try:
        refresh_playtime_counter_label()
    except Exception:
        pass
    try:
        cps_status_heartbeat_job = root.after(CPS_STATUS_HEARTBEAT_INTERVAL_MS, _run_cps_status_heartbeat_tick)
    except Exception:
        cps_status_heartbeat_job = None


def start_cps_aux_lanes():
    global cps_logic_tick_job, cps_dirty_flush_job, cps_status_heartbeat_job
    if cps_logic_tick_job is None:
        try:
            cps_logic_tick_job = root.after(CPS_LOGIC_TICK_INTERVAL_MS, _run_cps_logic_tick)
        except Exception:
            cps_logic_tick_job = None
    if cps_dirty_flush_job is None:
        try:
            cps_dirty_flush_job = root.after(CPS_DIRTY_FLUSH_INTERVAL_MS, _run_cps_dirty_flush_tick)
        except Exception:
            cps_dirty_flush_job = None
    if cps_status_heartbeat_job is None:
        try:
            cps_status_heartbeat_job = root.after(CPS_STATUS_HEARTBEAT_INTERVAL_MS, _run_cps_status_heartbeat_tick)
        except Exception:
            cps_status_heartbeat_job = None


def _log_ui_health_summary(reason="shutdown"):
    global ui_health_summary_logged
    if ui_health_summary_logged:
        return
    if not ENABLE_UI_HEALTH_SUMMARY:
        return
    ui_health_summary_logged = True
    _track_runtime_queue_watermarks()
    flush_total = max(1, int(cps_dirty_flush_count))
    flush_hits = int(cps_dirty_flush_hit_count)
    flush_misses = int(cps_dirty_flush_miss_count)
    flush_hit_rate = float(flush_hits) / float(max(1, flush_hits + flush_misses))
    logger.info(
        "UI health summary (%s): lanes{50ms=%s 250ms=%s 500ms=%s 1s=%s} dirty{marks=%s flushes=%s hits=%s misses=%s hit_rate=%.2f} "
        "display{timed_calls=%s light_calls=%s var_sets=%s var_skips=%s widget_sets=%s widget_skips=%s gating_disabled=%s} "
        "banner{apply=%s skip=%s} event_visual{apply=%s skip=%s} "
        "queues{notifications_max=%s toast_max=%s overlay_max=%s particles_max=%s floating_max=%s}",
        str(reason or "shutdown"),
        int(cps_tick_count),
        int(cps_logic_tick_count),
        int(cps_dirty_flush_count),
        int(cps_status_heartbeat_count),
        int(cps_ui_dirty_mark_count),
        int(cps_dirty_flush_count),
        flush_hits,
        flush_misses,
        float(flush_hit_rate),
        int(update_display_timed_logic_count),
        int(update_display_light_count),
        int(update_display_var_set_count),
        int(update_display_var_skip_count),
        int(update_display_widget_set_count),
        int(update_display_widget_skip_count),
        bool(COOKIE_DISABLE_UI_GATING),
        int(community_goal_banner_apply_count),
        int(community_goal_banner_skip_count),
        int(active_event_visual_apply_count),
        int(active_event_visual_skip_count),
        int(max_notifications_queue_seen),
        int(max_achievement_toast_queue_seen),
        int(max_level_up_overlay_queue_seen),
        int(max_effect_particles_seen),
        int(max_floating_text_effects_seen),
    )


def _request_smoke_loop_exit(reason=""):
    global smoke_loop_exit_requested
    if not SMOKE_LOOP_MODE or smoke_loop_exit_requested:
        return
    smoke_loop_exit_requested = True
    try:
        _flush_cps_ui_dirty()
    except Exception:
        pass
    avg_cps_tick_ms = cps_tick_total_ms / max(1, int(cps_tick_count))
    avg_display_timed_ms = update_display_timed_logic_total_ms / max(1, int(update_display_timed_logic_count))
    avg_display_light_ms = update_display_light_total_ms / max(1, int(update_display_light_count))
    logger.info(
        "Smoke loop exiting (%s): ticks=%s/%s cps_avg=%.3fms display_timed_avg=%.3fms display_light_avg=%.3fms "
        "logic_ticks=%s dirty_flush=%s heartbeat=%s",
        str(reason or "complete"),
        int(cps_tick_count),
        int(SMOKE_LOOP_TICKS),
        float(avg_cps_tick_ms),
        float(avg_display_timed_ms),
        float(avg_display_light_ms),
        int(cps_logic_tick_count),
        int(cps_dirty_flush_count),
        int(cps_status_heartbeat_count),
    )
    _log_ui_health_summary(reason=f"smoke:{reason or 'complete'}")
    try:
        root.quit()
    except Exception:
        pass


def _on_smoke_loop_timeout():
    _request_smoke_loop_exit("timeout")


def cps_tick():
    """Add cookies based on cookies-per-second."""
    global passive_cps_buffer, cps_tick_count, cps_tick_total_ms
    tick_start = time.perf_counter()
    cps_tick_count += 1
    cps = get_cps()
    passive_gain = passive_income_accumulator.step(cps)
    passive_cps_buffer = float(passive_income_accumulator.fractional_buffer)
    _track_runtime_queue_watermarks()
    if passive_gain > 0:
        add_cookies(passive_gain)
        _update_cookie_counter_fast()
        _mark_cps_ui_dirty(force_panel=False)
    if SMOKE_LOOP_MODE and int(cps_tick_count) >= int(SMOKE_LOOP_TICKS):
        cps_tick_total_ms += (time.perf_counter() - tick_start) * 1000.0
        _request_smoke_loop_exit("tick-target")
        return
    cps_tick_total_ms += (time.perf_counter() - tick_start) * 1000.0
    try:
        root.after(CPS_TICK_INTERVAL_MS, cps_tick)
    except Exception:
        pass

def _set_merchant_widgets_visible(visible):
    if visible:
        if merchant_amount_label is not None:
            merchant_amount_label.pack(pady=(6, 2))
        if merchant_odds_label is not None:
            merchant_odds_label.pack(pady=(0, 2))
        if merchant_amount_entry is not None:
            merchant_amount_entry.pack(pady=2)
        if merchant_amount_hint_label is not None:
            merchant_amount_hint_label.pack(pady=(0, 2))
        if merchant_quickbet_frame is not None:
            merchant_quickbet_frame.pack(pady=(2, 2))
        if merchant_button is not None:
            merchant_button.pack(pady=(12, 8))
    else:
        if merchant_amount_label is not None:
            merchant_amount_label.pack_forget()
        if merchant_odds_label is not None:
            merchant_odds_label.pack_forget()
        if merchant_amount_entry is not None:
            merchant_amount_entry.pack_forget()
        if merchant_amount_hint_label is not None:
            merchant_amount_hint_label.pack_forget()
        if merchant_quickbet_frame is not None:
            merchant_quickbet_frame.pack_forget()
        if merchant_button is not None:
            merchant_button.pack_forget()


def _merchant_suggested_bet():
    if clicks <= 0:
        return 0
    return max(1, min(clicks, int(clicks * 0.1)))


def _sanitize_bet_input(raw_value):
    return str(raw_value).replace(",", "").replace("_", "").strip()


def set_merchant_bet_fraction(fraction):
    if merchant_amount_entry is None:
        return
    if clicks <= 0:
        notify("You need cookies before placing a merchant bet.")
        return
    safe_fraction = max(0.0, min(1.0, float(fraction)))
    bet = max(1, int(clicks * safe_fraction))
    bet = min(bet, clicks)
    merchant_amount_entry.delete(0, tk.END)
    merchant_amount_entry.insert(0, str(bet))
    try:
        merchant_amount_entry.focus_set()
    except Exception:
        pass


def on_merchant_bet_submit(event=None):
    merchant_double_or_nothing()
    return "break"


def _cancel_rift_event_schedule():
    global rift_event_job, rift_event_next_due_ts
    try:
        if rift_event_job is not None:
            root.after_cancel(rift_event_job)
    except Exception:
        pass
    rift_event_job = None
    rift_event_next_due_ts = 0.0


def _calculate_rift_event_reward_profile():
    """Derive rift rewards from the same universal level reward scaling."""
    level_now = max(1, int(level))
    level_cookie_bonus = max(RIFT_REWARD_COOKIE_BASE_MIN, int(calculate_level_cookie_bonus(level_now)))
    economy_anchor = max(RIFT_REWARD_COOKIE_BASE_MIN, int(_level_reward_economy_anchor()))

    cookie_unit = max(
        RIFT_REWARD_COOKIE_BASE_MIN,
        int(
            min(
                level_cookie_bonus * RIFT_REWARD_COOKIE_LEVEL_SCALE,
                economy_anchor * RIFT_REWARD_COOKIE_ANCHOR_SCALE,
            )
        ),
    )
    cookie_log_bump = min(RIFT_REWARD_LOG_BUMP_CAP, math.log10(level_now + 9.0) * RIFT_REWARD_LOG_BUMP_SCALE)
    cookie_unit = int(cookie_unit * (1.0 + cookie_log_bump))

    shard_curve = RIFT_REWARD_SHARD_BASE_MIN + min(
        RIFT_REWARD_SHARD_LOG_CAP,
        math.log10(level_now + 9.0) * RIFT_REWARD_SHARD_LOG_SCALE,
    )
    shard_base = max(
        RIFT_REWARD_SHARD_BASE_MIN,
        min(RIFT_REWARD_SHARD_BASE_MAX, int(round(shard_curve))),
    )

    return {
        "cookie_unit": max(RIFT_REWARD_COOKIE_BASE_MIN, int(cookie_unit)),
        "shard_base": max(RIFT_REWARD_SHARD_BASE_MIN, int(shard_base)),
    }


def _build_rift_event_offer():
    reward_profile = _calculate_rift_event_reward_profile()
    cookie_unit = max(RIFT_REWARD_COOKIE_BASE_MIN, int(reward_profile.get("cookie_unit", RIFT_REWARD_COOKIE_BASE_MIN)))
    shard_base = max(RIFT_REWARD_SHARD_BASE_MIN, int(reward_profile.get("shard_base", RIFT_REWARD_SHARD_BASE_MIN)))
    cookie_hard_cap = max(cookie_unit, int(cookie_unit * RIFT_EVENT_COOKIE_HARD_CAP_MULTIPLIER))
    shard_hard_cap = calculate_chrono_shard_reward(shard_base + RIFT_EVENT_SHARD_HARD_CAP_EXTRA)

    cache_shards = min(
        shard_hard_cap,
        calculate_chrono_shard_reward(random.randint(shard_base, shard_base + 2)),
    )
    cache_cookies = min(
        cookie_hard_cap,
        max(RIFT_REWARD_COOKIE_BASE_MIN, int(cookie_unit * random.uniform(0.85, 1.10))),
    )

    relay_stabilize_shards = min(
        shard_hard_cap,
        calculate_chrono_shard_reward(random.randint(shard_base + 1, shard_base + 3)),
    )
    relay_overdrive_shards = min(
        shard_hard_cap,
        calculate_chrono_shard_reward(random.randint(max(1, shard_base - 1), shard_base + 1)),
    )

    offers = [
        {
            "id": "fractured_cache",
            "icon": "🌀",
            "title": "Fractured Cache",
            "subtitle": "A drifting vault is tearing open.",
            "description": "Choose one compact reward before the cache collapses back into the void.",
            "payload": {
                "cache_shards": int(cache_shards),
                "cache_cookies": int(cache_cookies),
            },
            "choices": [
                {
                    "key": "extract_shards",
                    "title": "Extract Shards",
                    "detail": f"Gain +{format_chrono_shards(cache_shards)} Chrono Shards immediately.",
                    "button": "Extract",
                    "card_bg": "#2e1065",
                    "border": "#7e22ce",
                    "title_fg": "#f3e8ff",
                    "detail_fg": "#d8b4fe",
                    "normal_bg": "#ddd6fe",
                    "hover_bg": "#c4b5fd",
                },
                {
                    "key": "mint_cookies",
                    "title": "Crystallize Cookies",
                    "detail": f"Gain +{format_cookies(cache_cookies)} cookies instantly.",
                    "button": "Mint",
                    "card_bg": "#1e1b4b",
                    "border": "#6d28d9",
                    "title_fg": "#ede9fe",
                    "detail_fg": "#c4b5fd",
                    "normal_bg": "#e0e7ff",
                    "hover_bg": "#c7d2fe",
                },
            ],
        },
        {
            "id": "anomaly_relay",
            "icon": "⚛️",
            "title": "Anomaly Relay",
            "subtitle": "A power relay is spiking hard.",
            "description": "Stabilize for steady shards or overclock for a brief production spike.",
            "payload": {
                "stabilize_shards": int(relay_stabilize_shards),
                "overdrive_shards": int(relay_overdrive_shards),
            },
            "choices": [
                {
                    "key": "stabilize",
                    "title": "Stabilize Relay",
                    "detail": f"Gain +{format_chrono_shards(relay_stabilize_shards)} Chrono Shards.",
                    "button": "Stabilize",
                    "card_bg": "#1f1b4b",
                    "border": "#7c3aed",
                    "title_fg": "#ede9fe",
                    "detail_fg": "#c4b5fd",
                    "normal_bg": "#ddd6fe",
                    "hover_bg": "#c4b5fd",
                },
                {
                    "key": "overclock",
                    "title": "Overclock Output",
                    "detail": (
                        f"Gain +{format_chrono_shards(relay_overdrive_shards)} Chrono Shards and "
                        f"+35% click/passive for {RIFT_OVERDRIVE_DURATION_SEC}s."
                    ),
                    "button": "Overclock",
                    "card_bg": "#3b0764",
                    "border": "#a855f7",
                    "title_fg": "#f5d0fe",
                    "detail_fg": "#e9d5ff",
                    "normal_bg": "#f5d0fe",
                    "hover_bg": "#e9d5ff",
                },
            ],
        },
    ]

    toll_cost = min(
        cookie_hard_cap,
        max(250, int(cookie_unit * random.uniform(0.55, 0.80))),
    )
    toll_shards = min(
        shard_hard_cap,
        calculate_chrono_shard_reward(random.randint(shard_base + 2, shard_base + 4)),
    )
    debris_cookie_min = max(
        RIFT_REWARD_COOKIE_BASE_MIN,
        int(toll_cost * RIFT_TITHE_LOOT_COOKIE_MIN_RATIO),
    )
    debris_cookie_max = max(
        debris_cookie_min,
        int(toll_cost * RIFT_TITHE_LOOT_COOKIE_MAX_RATIO),
    )
    debris_cookies = min(
        cookie_hard_cap,
        random.randint(debris_cookie_min, debris_cookie_max),
    )
    debris_shard_min_raw = max(1, shard_base - RIFT_TITHE_LOOT_SHARD_LOSS_MAX)
    debris_shard_max_raw = max(
        debris_shard_min_raw,
        shard_base - RIFT_TITHE_LOOT_SHARD_LOSS_MIN,
    )
    debris_shards = min(
        shard_hard_cap,
        calculate_chrono_shard_reward(random.randint(debris_shard_min_raw, debris_shard_max_raw)),
    )
    offers.append(
        {
            "id": "temporal_tithe",
            "icon": "⏳",
            "title": "Temporal Tithe",
            "subtitle": "Rift custodians demand an offering.",
            "description": "Pay the toll for a shard windfall or scavenge loose debris.",
            "payload": {
                "toll_cost": int(toll_cost),
                "toll_shards": int(toll_shards),
                "debris_cookies": int(debris_cookies),
                "debris_shards": int(debris_shards),
            },
            "choices": [
                {
                    "key": "pay_tithe",
                    "title": "Pay the Tithe",
                    "detail": (
                        f"Spend {format_cookies(toll_cost)} cookies for "
                        f"+{format_chrono_shards(toll_shards)} Chrono Shards."
                    ),
                    "button": "Pay",
                    "card_bg": "#2e1065",
                    "border": "#9333ea",
                    "title_fg": "#f3e8ff",
                    "detail_fg": "#d8b4fe",
                    "normal_bg": "#ddd6fe",
                    "hover_bg": "#c4b5fd",
                },
                {
                    "key": "loot_debris",
                    "title": "Loot Debris",
                    "detail": (
                        f"Gain +{format_cookies(debris_cookies)} cookies and a small "
                        f"+{format_chrono_shards(debris_shards)} Chrono Shards."
                    ),
                    "button": "Loot",
                    "card_bg": "#1e1b4b",
                    "border": "#7c3aed",
                    "title_fg": "#ede9fe",
                    "detail_fg": "#c4b5fd",
                    "normal_bg": "#e0e7ff",
                    "hover_bg": "#c7d2fe",
                },
            ],
        }
    )

    return random.choice(offers) if offers else None


def _apply_rift_event_choice(event_offer, choice_key):
    global rift_overdrive_until_ts
    offer = event_offer if isinstance(event_offer, dict) else {}
    payload = offer.get("payload", {}) if isinstance(offer.get("payload", {}), dict) else {}
    event_id = str(offer.get("id", "")).strip()
    choice = str(choice_key or "").strip()

    if event_id == "fractured_cache":
        if choice == "extract_shards":
            gained = int(payload.get("cache_shards", 0))
            add_chrono_shards(gained)
            queue_random_event_toast(
                "Fractured Cache",
                f"+{format_chrono_shards(gained)} Chrono Shards secured.",
                icon="🌀",
                accent="#7e22ce",
                header_fg="#d8b4fe",
            )
            notify(f"🌀 Fractured Cache: +{format_chrono_shards(gained)} Chrono Shards.")
            return True
        if choice == "mint_cookies":
            gain = int(payload.get("cache_cookies", 0))
            granted = int(add_cookies(gain, apply_event_multiplier=False))
            queue_random_event_toast(
                "Fractured Cache",
                f"+{format_cookies(granted)} cookies minted.",
                icon="🌀",
                accent="#6d28d9",
                header_fg="#c4b5fd",
            )
            notify(f"🌀 Fractured Cache: +{format_cookies(granted)} cookies.")
            return granted > 0

    if event_id == "anomaly_relay":
        if choice == "stabilize":
            gained = int(payload.get("stabilize_shards", 0))
            add_chrono_shards(gained)
            queue_random_event_toast(
                "Anomaly Relay Stabilized",
                f"+{format_chrono_shards(gained)} Chrono Shards.",
                icon="⚛️",
                accent="#7c3aed",
                header_fg="#ddd6fe",
            )
            notify(f"⚛️ Anomaly Relay stabilized: +{format_chrono_shards(gained)} Chrono Shards.")
            return True
        if choice == "overclock":
            gained = int(payload.get("overdrive_shards", 0))
            add_chrono_shards(gained)
            rift_overdrive_until_ts = max(
                float(rift_overdrive_until_ts),
                time.time() + float(RIFT_OVERDRIVE_DURATION_SEC),
            )
            queue_random_event_toast(
                "Rift Overdrive",
                f"+35% click/passive for {RIFT_OVERDRIVE_DURATION_SEC}s.",
                icon="⚛️",
                accent="#a855f7",
                header_fg="#f5d0fe",
            )
            notify(
                f"⚛️ Rift Overdrive active for {RIFT_OVERDRIVE_DURATION_SEC}s "
                f"(+{format_chrono_shards(gained)} Chrono Shards)."
            )
            return True

    if event_id == "temporal_tithe":
        if choice == "pay_tithe":
            toll_cost = max(0, int(payload.get("toll_cost", 0)))
            toll_paid = True if toll_cost <= 0 else spend_cookies(toll_cost)
            if not toll_paid:
                notify("⏳ Temporal Tithe: not enough cookies for the toll.")
                return False
            gained = int(payload.get("toll_shards", 0))
            add_chrono_shards(gained)
            queue_random_event_toast(
                "Temporal Tithe Paid",
                f"Spent {format_cookies(toll_cost)} | +{format_chrono_shards(gained)} shards.",
                icon="⏳",
                accent="#7e22ce",
                header_fg="#d8b4fe",
            )
            notify(
                f"⏳ Temporal Tithe: -{format_cookies(toll_cost)} cookies, "
                f"+{format_chrono_shards(gained)} Chrono Shards."
            )
            return True
        if choice == "loot_debris":
            cookie_gain = int(payload.get("debris_cookies", 0))
            shard_gain = int(payload.get("debris_shards", 0))
            granted = int(add_cookies(cookie_gain, apply_event_multiplier=False))
            add_chrono_shards(shard_gain)
            queue_random_event_toast(
                "Temporal Debris",
                f"+{format_cookies(granted)} cookies | +{format_chrono_shards(shard_gain)} shards.",
                icon="⏳",
                accent="#6d28d9",
                header_fg="#c4b5fd",
            )
            notify(
                f"⏳ Temporal Debris: +{format_cookies(granted)} cookies and "
                f"+{format_chrono_shards(shard_gain)} Chrono Shards."
            )
            return True

    return False


def trigger_rift_event():
    global rift_event_modal_open
    if not _should_show_chrono_ui():
        return False
    if bool(rift_event_modal_open):
        return False
    offer = _build_rift_event_offer()
    if not isinstance(offer, dict):
        return False

    rift_event_modal_open = True
    try:
        choice = open_rift_event_choice_modal(offer)
    finally:
        rift_event_modal_open = False

    if not choice:
        queue_random_event_toast(
            "Rift Event Skipped",
            "You ignored the anomaly this time.",
            icon="🌀",
            accent="#4c1d95",
            header_fg="#c4b5fd",
        )
        notify("🌀 Rift Event skipped.")
        return False

    changed = _apply_rift_event_choice(offer, choice)
    if changed:
        update_display(force_panel_refresh=True)
        schedule_achievement_check(force=True)
        schedule_save(850)
    return changed


def run_rift_event():
    global rift_event_job, rift_event_next_due_ts
    rift_event_job = None
    rift_event_next_due_ts = 0.0
    try:
        trigger_rift_event()
    except Exception as exc:
        logger.warning("Rift event failed: %s", exc)
    finally:
        schedule_rift_event()


def schedule_rift_event():
    global rift_event_job, rift_event_next_due_ts
    _cancel_rift_event_schedule()
    if not _should_show_chrono_ui():
        return
    delay_min, delay_max = get_rift_event_delay_window_ms()
    delay = random.randint(delay_min, delay_max)
    rift_event_next_due_ts = time.time() + (delay / 1000.0)
    try:
        rift_event_job = root.after(delay, run_rift_event)
    except Exception:
        rift_event_job = None
        rift_event_next_due_ts = 0.0


def trigger_crit_frenzy_event():
    global crit_frenzy_until_ts
    crit_frenzy_until_ts = max(
        crit_frenzy_until_ts,
        time.time() + CRIT_FRENZY_DURATION_SEC,
    )
    play_sfx("event_crit_start")
    queue_random_event_toast(
        "Crit Frenzy",
        f"100% crit chance for {CRIT_FRENZY_DURATION_SEC}s.",
        icon="🩸",
        accent="#ef4444",
        header_fg="#fca5a5",
    )
    notify(f"🩸 Crit Frenzy! 100% crit chance for {CRIT_FRENZY_DURATION_SEC}s.")
    update_display(force_panel_refresh=True)


def trigger_festival_time_event():
    global festival_until_ts
    festival_until_ts = max(
        festival_until_ts,
        time.time() + FESTIVAL_DURATION_SEC,
    )
    play_sfx("event_festival_start")
    queue_random_event_toast(
        "Festival Time",
        f"All shop prices are 50% off for {FESTIVAL_DURATION_SEC}s.",
        icon="🎊",
        accent="#f59e0b",
        header_fg="#fcd34d",
    )
    notify(f"🎊 Festival Time! All shop prices are 50% off for {FESTIVAL_DURATION_SEC}s.")
    update_display(force_panel_refresh=True)


def trigger_mouse_invasion_event():
    current_cookies = int(max(0, economy_state.cookies))
    loss_pct = random.uniform(MOUSE_INVASION_MIN_LOSS_PCT, MOUSE_INVASION_MAX_LOSS_PCT)
    if current_cookies <= 0:
        queue_random_event_toast(
            "Mouse Invasion",
            "Mice arrived, but you had no cookies to steal.",
            icon="🐭",
            accent="#64748b",
            header_fg="#cbd5e1",
        )
        notify("🐭 Mouse Invasion! They found no cookies to steal.")
        return
    loss_amount = max(1, int(round(current_cookies * loss_pct)))
    economy_state.cookies = max(0.0, economy_state.cookies - loss_amount)
    sync_legacy_economy_fields()
    queue_random_event_toast(
        "Mouse Invasion",
        f"Lost {loss_pct * 100:.1f}% ({format_cookies(loss_amount)} cookies).",
        icon="🐭",
        accent="#64748b",
        header_fg="#cbd5e1",
    )
    notify(
        f"🐭 Mouse Invasion! Lost {loss_pct * 100:.1f}% "
        f"({format_cookies(loss_amount)} cookies)."
    )
    update_display(force_panel_refresh=True)


def trigger_bad_luck_event():
    global bad_luck_purchases_remaining
    bad_luck_purchases_remaining = BAD_LUCK_PURCHASE_COUNT
    play_sfx("event_bad_luck_start")
    queue_random_event_toast(
        "Bad Luck",
        f"Next {BAD_LUCK_PURCHASE_COUNT} purchases cost 50% more.",
        icon="💔",
        accent="#e11d48",
        header_fg="#fda4af",
    )
    notify(
        f"💔 Bad Luck! Your next {BAD_LUCK_PURCHASE_COUNT} purchases cost 50% more."
    )
    update_display(force_panel_refresh=True)


def trigger_gamble_event():
    current_cookies = int(max(0, economy_state.cookies))
    if current_cookies <= 0:
        queue_random_event_toast(
            "Gamble Cancelled",
            "No cookies available to gamble.",
            icon="🎲",
            accent="#6b7280",
            header_fg="#d1d5db",
        )
        notify("🎲 Gamble cancelled: you have no cookies.")
        return

    try:
        accepted = ask_gamble_roll(current_cookies)
    except Exception:
        accepted = False
    if not accepted:
        queue_random_event_toast(
            "Gamble Skipped",
            "You declined the gamble.",
            icon="🎲",
            accent="#6b7280",
            header_fg="#d1d5db",
        )
        notify("🎲 Gamble skipped.")
        return

    current_cookies = int(max(0, economy_state.cookies))
    if current_cookies <= 0:
        queue_random_event_toast(
            "Gamble Cancelled",
            "No cookies available to gamble.",
            icon="🎲",
            accent="#6b7280",
            header_fg="#d1d5db",
        )
        notify("🎲 Gamble cancelled: you have no cookies.")
        return

    if random.random() < 0.5:
        gain = add_cookies(current_cookies, apply_event_multiplier=False)
        queue_random_event_toast(
            "Gamble Win",
            f"+{format_cookies(gain)} cookies.",
            icon="🎲",
            accent="#16a34a",
            header_fg="#86efac",
        )
        notify(f"🎲 Gamble win! +{format_cookies(gain)} cookies.")
    else:
        loss_amount = max(1, int(current_cookies * 0.5))
        economy_state.cookies = max(0.0, economy_state.cookies - loss_amount)
        sync_legacy_economy_fields()
        queue_random_event_toast(
            "Gamble Loss",
            f"-{format_cookies(loss_amount)} cookies.",
            icon="🎲",
            accent="#b91c1c",
            header_fg="#fca5a5",
        )
        notify(f"🎲 Gamble loss! -{format_cookies(loss_amount)} cookies.")

    update_display(force_panel_refresh=True)
    schedule_achievement_check(force=True)


def trigger_nagyapa_blessing_event():
    global nagyapa_blessing_until_ts
    if not has_nagyapa_set_equipped():
        return False
    nagyapa_blessing_until_ts = max(
        nagyapa_blessing_until_ts,
        time.time() + NAGYAPA_BLESSING_DURATION_SEC,
    )
    play_sfx("event_blessing_start")
    queue_random_event_toast(
        "Nagyapa's Blessing",
        f"Cookie gains are +25% for {NAGYAPA_BLESSING_DURATION_SEC}s.",
        icon="👴",
        accent="#16a34a",
        header_fg="#86efac",
    )
    notify(
        "👴 Nagyapa's Blessing! Cookie gains are +25% for "
        f"{NAGYAPA_BLESSING_DURATION_SEC}s."
    )
    update_display(force_panel_refresh=True)
    return True


def trigger_xp_frenzy_event():
    global xp_frenzy_until_ts
    xp_frenzy_until_ts = max(
        xp_frenzy_until_ts,
        time.time() + XP_FRENZY_DURATION_SEC,
    )
    play_sfx("event_xp_start")
    queue_random_event_toast(
        "XP Frenzy",
        f"XP gains are x{XP_FRENZY_GAIN_MULTIPLIER:.0f} for {XP_FRENZY_DURATION_SEC}s.",
        icon="📘",
        accent="#2563eb",
        header_fg="#bfdbfe",
    )
    notify(
        f"📘 XP Frenzy! XP gains are x{XP_FRENZY_GAIN_MULTIPLIER:.0f} for "
        f"{XP_FRENZY_DURATION_SEC}s."
    )
    update_display(force_panel_refresh=True)
    return True


def trigger_random_event():
    process_timed_random_events(notify_expired=False)
    now_ts = time.time()
    event_choices = []
    if not is_crit_frenzy_active(now_ts):
        event_choices.append("crit_frenzy")
    if not is_festival_active(now_ts):
        event_choices.append("festival_time")
    event_choices.append("mouse_invasion")
    if bad_luck_purchases_remaining <= 0:
        event_choices.append("bad_luck")
    event_choices.append("gamble")
    if has_nagyapa_set_equipped() and not is_nagyapa_blessing_active(now_ts):
        event_choices.append("nagyapa_blessing")
    if not is_xp_frenzy_active(now_ts):
        event_choices.append("xp_frenzy")

    if not event_choices:
        return

    gambling_theme_equipped = has_gambling_theme_set_equipped()
    weighted = []
    for event_name in event_choices:
        weight = max(1, int(EVENT_WEIGHTS.get(event_name, 1)))
        if event_name == "gamble" and gambling_theme_equipped:
            weight = max(1, int(round(weight * GAMBLING_THEME_EVENT_WEIGHT_MULTIPLIER)))
        weighted.extend([event_name] * weight)
    chosen_event = random.choice(weighted)
    if COOKIE_DEBUG:
        logger.debug(
            "[EVENT] Trigger random event=%s candidates=%s gambling_theme=%s",
            chosen_event,
            event_choices,
            gambling_theme_equipped,
        )

    if chosen_event == "crit_frenzy":
        trigger_crit_frenzy_event()
    elif chosen_event == "festival_time":
        trigger_festival_time_event()
    elif chosen_event == "mouse_invasion":
        trigger_mouse_invasion_event()
    elif chosen_event == "bad_luck":
        trigger_bad_luck_event()
    elif chosen_event == "gamble":
        trigger_gamble_event()
    elif chosen_event == "nagyapa_blessing":
        trigger_nagyapa_blessing_event()
    elif chosen_event == "xp_frenzy":
        trigger_xp_frenzy_event()

    schedule_save(900)


def run_random_event():
    global random_event_job
    random_event_job = None
    trigger_random_event()
    schedule_random_event()


def schedule_random_event():
    global random_event_job
    try:
        if random_event_job is not None:
            root.after_cancel(random_event_job)
    except Exception:
        pass
    random_event_job = None
    delay = random.randint(RANDOM_EVENT_MIN_DELAY_MS, RANDOM_EVENT_MAX_DELAY_MS)
    if COOKIE_DEBUG:
        logger.debug("[EVENT] Scheduled next random event in %sms", delay)
    try:
        random_event_job = root.after(delay, run_random_event)
    except Exception:
        random_event_job = None


def schedule_merchant_event():
    """Schedule next merchant event to appear in 5-15 minutes."""
    global merchant_spawn_job
    try:
        if merchant_spawn_job is not None:
            root.after_cancel(merchant_spawn_job)
    except Exception:
        pass
    delay = random.randint(MERCHANT_MIN_DELAY_MS, MERCHANT_MAX_DELAY_MS)
    if COOKIE_DEBUG:
        logger.debug("[EVENT] Scheduled merchant spawn in %sms", delay)
    try:
        merchant_spawn_job = root.after(delay, spawn_merchant_event)
    except Exception:
        merchant_spawn_job = None

def spawn_merchant_event():
    """Show merchant button for a limited time."""
    global merchant_active, merchant_spawn_job, merchant_timeout_job
    merchant_spawn_job = None
    if merchant_active:
        return
    if merchant_button is None or merchant_amount_label is None or merchant_amount_entry is None:
        return
    suggested_bet = _merchant_suggested_bet()
    merchant_win_chance = get_merchant_win_chance()
    win_percent = merchant_win_chance * 100.0
    lose_percent = max(0.0, 100.0 - win_percent)
    merchant_amount_label.config(text=f"Merchant Wager ({win_percent:.0f}% win / {lose_percent:.0f}% lose)")
    if merchant_odds_label is not None:
        merchant_odds_label.config(
            text=(
                "Lose = merchant keeps your stake. "
                f"Suggested bet: {format_cookies(suggested_bet)}"
            )
        )
    merchant_active = True
    _set_merchant_widgets_visible(True)
    merchant_amount_entry.delete(0, tk.END)
    if suggested_bet > 0:
        merchant_amount_entry.insert(0, str(suggested_bet))
    notify("Merchant arrived. Choose a stake, then roll. Win doubles stake, loss takes stake.")
    play_merchant_entrance()
    try:
        merchant_amount_entry.focus_set()
    except Exception:
        pass
    try:
        if merchant_timeout_job is not None:
            root.after_cancel(merchant_timeout_job)
    except Exception:
        pass
    try:
        merchant_timeout_job = root.after(MERCHANT_VISIBLE_MS, merchant_timeout)
    except Exception:
        merchant_timeout_job = None

def merchant_timeout():
    """Hide merchant if user does not click in time."""
    global merchant_active, merchant_timeout_job
    merchant_timeout_job = None
    if not merchant_active:
        return
    merchant_active = False
    _set_merchant_widgets_visible(False)
    stop_merchant_pulse()
    notify("Merchant left before you placed a wager.")
    schedule_merchant_event()

def merchant_double_or_nothing():
    """Risk bet with a small house edge to stabilize late-game inflation."""
    global merchant_active, merchant_timeout_job
    if not merchant_active:
        return

    if merchant_amount_entry is None:
        notify("Merchant input is unavailable.")
        return
    raw_bet = _sanitize_bet_input(merchant_amount_entry.get())
    if not raw_bet:
        notify("Enter how many cookies to bet.")
        return
    try:
        bet = int(raw_bet)
    except Exception:
        notify("Bet must be a whole number.")
        return
    if bet <= 0:
        notify("Bet must be greater than 0.")
        return
    if bet > clicks:
        missing = max(0, int(bet) - int(clicks))
        notify(
            f"Not enough cookies for this wager. Need {format_cookies(bet)} "
            f"(missing {format_cookies(missing)}). You have {format_cookies(clicks)}."
        )
        return

    merchant_active = False
    try:
        if merchant_timeout_job is not None:
            root.after_cancel(merchant_timeout_job)
    except Exception:
        pass
    merchant_timeout_job = None

    _set_merchant_widgets_visible(False)
    stop_merchant_pulse()

    if not spend_cookies(bet):
        notify("Merchant deal cancelled: your balance changed and the stake is no longer available.")
        update_display(force_panel_refresh=True)
        schedule_merchant_event()
        return

    merchant_win_chance = get_merchant_win_chance()
    if random.random() < merchant_win_chance:
        payout = bet * 2
        add_cookies(payout)
        play_sfx("merchant_win")
        notify(
            "Merchant deal won. "
            f"Stake {format_cookies(bet)} -> payout {format_cookies(payout)} "
            f"(net +{format_cookies(bet)})."
        )
    else:
        play_sfx("merchant_lose")
        notify(f"Merchant took {format_cookies(bet)} cookies and left.")

    update_display(force_panel_refresh=True)
    schedule_achievement_check(force=True)
    save_game()
    schedule_merchant_event()

def calculate_xp_for_level(level_num):
    """Calculate XP needed for a specific level with softer late-game growth."""
    lvl = max(1, int(level_num))
    exponential_component = 75 * (1.10 ** (lvl - 1))
    linear_component = (lvl - 1) * 18
    return max(60, int(round(exponential_component + linear_component)))

def format_cookies(amount):
    return f"{int(amount):,}"


def _pp_label(amount):
    return "PP" if int(amount) == 1 else "PPs"


def format_pp(amount):
    value = max(0, int(amount))
    return f"{format_cookies(value)} {_pp_label(value)}"


def format_chrono_shards(amount):
    return f"{max(0, int(amount)):,}"


def format_unix_timestamp(ts_value):
    try:
        ts_num = int(ts_value)
    except Exception:
        return "-"
    if ts_num <= 0:
        return "-"
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts_num))
    except Exception:
        return "-"

def format_multiplier(value):
    rounded = round(float(value))
    if abs(float(value) - rounded) < 1e-9:
        return str(int(rounded))
    return f"{float(value):.2f}"

def calculate_level_reward_multiplier(level_num):
    """Level-up cookie rewards scale directly with level."""
    return 1.0 + max(0, level_num - 1) * 0.10


def _level_reward_anti_farm_multiplier():
    """Reduce level-up payout when XP gain multipliers are stacked very high."""
    xp_mult = max(1.0, float(get_xp_gain_multiplier()))
    overflow = max(0.0, xp_mult - 1.0)
    damped = 1.0 / (1.0 + (overflow * LEVEL_REWARD_XP_DAMPING))
    return max(LEVEL_REWARD_ANTI_FARM_MIN_SCALE, min(1.0, float(damped)))


def _apply_level_reward_softcap(raw_value, economy_anchor):
    value = max(0.0, float(raw_value))
    anchor = max(700.0, float(economy_anchor))
    softcap_start = max(700.0, anchor * LEVEL_REWARD_SOFTCAP_START_ANCHOR_RATIO)
    hard_cap = max(softcap_start, anchor * LEVEL_REWARD_SOFTCAP_HARD_CAP_RATIO)
    if value <= softcap_start:
        return int(value)
    overflow_ratio = value / max(1.0, softcap_start)
    softened = softcap_start * (overflow_ratio ** LEVEL_REWARD_SOFTCAP_EXPONENT)
    return int(min(hard_cap, softened))


def _level_reward_economy_anchor():
    """Estimate current economy scale so level rewards stay useful late-game."""
    current_cookies = max(0.0, float(getattr(economy_state, "cookies", 0.0)))
    passive_cps = max(0.0, float(get_cps()))
    click_value = max(1.0, float(get_effective_click_value()))
    income_anchor = max(passive_cps * 75.0, click_value * 300.0)
    stash_anchor = current_cookies * 0.01

    next_costs = []
    for building_cfg in economy_engine.config.buildings:
        tier_id = str(building_cfg.get("id", "")).strip()
        if not tier_id:
            continue
        owned = int(max(0, economy_state.buildings.get(tier_id, 0)))
        if not economy_engine.building_unlocked(economy_state, tier_id) and owned <= 0:
            continue
        remaining_capacity = economy_engine.building_remaining_capacity(economy_state, tier_id)
        if remaining_capacity is not None and remaining_capacity <= 0:
            continue
        try:
            next_costs.append(max(1, int(economy_engine.next_building_cost(tier_id, owned))))
        except Exception:
            continue

    next_costs.sort()
    purchase_anchor = next_costs[-1] if next_costs else 0
    if len(next_costs) >= 2:
        purchase_anchor = int(round((next_costs[-1] * 0.70) + (next_costs[-2] * 0.30)))

    return max(700, int(max(income_anchor, stash_anchor, float(purchase_anchor))))


def _scale_level_building_reward(level_num):
    """Return (tier_id, quantity, nominal_value) for the free building reward."""
    candidates = []
    fallback = []
    for building_cfg in economy_engine.config.buildings:
        tier_id = str(building_cfg.get("id", "")).strip()
        if not tier_id:
            continue
        owned = int(max(0, economy_state.buildings.get(tier_id, 0)))
        unlocked = economy_engine.building_unlocked(economy_state, tier_id) or owned > 0
        if not unlocked:
            continue
        remaining_capacity = economy_engine.building_remaining_capacity(economy_state, tier_id)
        if remaining_capacity is not None and remaining_capacity <= 0:
            continue
        # Keep Time Lab as a fallback so common rewards stay repeatable.
        if tier_id == "time_lab":
            fallback.append(tier_id)
            continue
        candidates.append(tier_id)

    if not candidates:
        candidates = fallback
    if not candidates:
        return None, 0, 0

    reward_tier = candidates[-1]
    reward_scale = _level_reward_anti_farm_multiplier()
    reward_target_value = max(
        int(calculate_level_cookie_bonus(level_num) * 0.80),
        int(_level_reward_economy_anchor() * 0.30),
    )
    reward_target_value = int(
        max(700, reward_target_value)
        * (
            LEVEL_REWARD_BUILDING_TARGET_BASE_SCALE
            + ((1.0 - LEVEL_REWARD_BUILDING_TARGET_BASE_SCALE) * reward_scale)
        )
    )
    current_owned = int(max(0, economy_state.buildings.get(reward_tier, 0)))
    remaining_capacity = economy_engine.building_remaining_capacity(economy_state, reward_tier)
    max_grant = min(24, max(1, int(level_num) // 5))
    if max_grant > 1:
        max_grant = max(
            1,
            int(
                round(
                    max_grant
                    * (
                        LEVEL_REWARD_BUILDING_GRANT_BASE_SCALE
                        + ((1.0 - LEVEL_REWARD_BUILDING_GRANT_BASE_SCALE) * reward_scale)
                    )
                )
            ),
        )
    if remaining_capacity is not None:
        max_grant = min(max_grant, int(max(0, remaining_capacity)))
    if max_grant <= 0:
        return None, 0, 0

    granted = 0
    nominal_value = 0
    while granted < max_grant:
        next_cost = max(1, int(economy_engine.next_building_cost(reward_tier, current_owned + granted)))
        if granted >= 1 and nominal_value >= reward_target_value:
            break
        nominal_value += next_cost
        granted += 1

    return reward_tier, max(1, granted), nominal_value


def calculate_milestone_click_upgrade_levels(level_num):
    """Milestone click reward scales by level and respects upgrade cap."""
    max_level = int(get_upgrade_level_cap("click_power"))
    current_level = int(max(0, economy_state.click_upgrade_level))
    remaining = max(0, max_level - current_level)
    if remaining <= 0:
        return 0
    scaled_levels = min(10, 2 + (max(0, int(level_num)) // 20))
    return max(1, min(remaining, scaled_levels))

def calculate_level_cookie_bonus(level_num):
    """Reward 1: scaled cookie bonus on every level up."""
    base_bonus = 500
    xp_component = int(calculate_xp_for_level(level_num) * 0.30)
    multiplier = calculate_level_reward_multiplier(level_num)
    legacy_bonus = max(700, int((base_bonus + xp_component) * multiplier))

    economy_anchor = _level_reward_economy_anchor()
    level_factor = min(0.55, 0.10 + (max(1, int(level_num)) * 0.0045))
    dynamic_bonus = int(economy_anchor * level_factor)
    stash_bonus = int(max(0.0, float(economy_state.cookies)) * min(0.02, 0.004 + (int(level_num) * 0.00012)))
    raw_bonus = max(legacy_bonus, dynamic_bonus, stash_bonus)
    anti_farm_scale = _level_reward_anti_farm_multiplier()
    scaled_bonus = int(raw_bonus * anti_farm_scale)
    softened_bonus = _apply_level_reward_softcap(scaled_bonus, economy_anchor)
    return max(700, softened_bonus)

def calculate_level20_choice_cookie_bonus(level_num):
    """Reward 4 option A: larger cookie payout every 20 levels."""
    economy_anchor = _level_reward_economy_anchor()
    per_level_bonus = calculate_level_cookie_bonus(level_num)
    stash_bonus = int(max(0.0, float(economy_state.cookies)) * min(0.16, 0.06 + (int(level_num) * 0.0012)))
    raw_bonus = max(
        25_000,
        int(calculate_xp_for_level(level_num) * 25),
        int(per_level_bonus * 8.0),
        int(economy_anchor * 2.2),
        stash_bonus,
    )
    anti_farm_scale = _level_reward_anti_farm_multiplier() ** LEVEL20_REWARD_XP_DAMPING_EXPONENT
    scaled_bonus = int(raw_bonus * anti_farm_scale)
    softened_bonus = _apply_level_reward_softcap(scaled_bonus, economy_anchor * 2.4)
    return max(25_000, softened_bonus)

def show_level_reward_popup(level_num, reward_lines):
    """Non-blocking level-up feedback (toast + VFX)."""
    queue_level_up_toast(level_num, reward_lines)
    play_level_up_celebration(level_num)


def ask_level20_reward_choice(level_num, cookie_payout):
    """Dedicated milestone dialog with explicit choices (no ambiguous yes/no/cancel wording)."""
    click_upgrade_levels = calculate_milestone_click_upgrade_levels(level_num)
    current_click = economy_engine.click_upgrade_multiplier(economy_state.click_upgrade_level)
    upgraded_level = int(economy_state.click_upgrade_level) + int(click_upgrade_levels)
    upgraded_click = economy_engine.click_upgrade_multiplier(upgraded_level)
    if click_upgrade_levels > 0:
        prompt = (
            f"Level {level_num} milestone reward:\n\n"
            f"Pick ONE reward:\n"
            f"1) +{format_cookies(cookie_payout)} cookies now\n"
            f"2) Free Click Upgrade (+{click_upgrade_levels} levels, "
            f"{format_multiplier(current_click)} -> {format_multiplier(upgraded_click)})"
        )
        choices = [
            ("cookies", f"Take +{format_cookies(cookie_payout)}", "#dcfce7", "#bbf7d0"),
            ("click_upgrade", f"Free Click +{click_upgrade_levels}", "#ede9fe", "#ddd6fe"),
        ]
    else:
        prompt = (
            f"Level {level_num} milestone reward:\n\n"
            f"Pick reward:\n"
            f"1) +{format_cookies(cookie_payout)} cookies now\n"
            f"2) Click Upgrade is already maxed"
        )
        choices = [
            ("cookies", f"Take +{format_cookies(cookie_payout)}", "#dcfce7", "#bbf7d0"),
        ]
    try:
        choice = _open_themed_choice_dialog(
            title=f"Level {level_num} Milestone Reward",
            message=prompt,
            choices=choices,
            parent=root,
            icon="🎁",
            accent="#f59e0b",
            default_key="cookies",
            cancel_key="cookies",
        )
    except Exception:
        choice = "cookies"
    return "click_upgrade" if choice == "click_upgrade" else "cookies"


def choose_level20_reward(level_num, cookie_payout):
    """Reward 4: let player choose between big payout and free click upgrade."""
    try:
        root.bell()
    except Exception:
        pass
    return ask_level20_reward_choice(level_num, cookie_payout)


def request_xp_bar_refresh(force=False):
    global last_xp_bar_refresh_ts
    now_perf = time.perf_counter()
    if bool(force) or (now_perf - float(last_xp_bar_refresh_ts)) >= XP_BAR_REFRESH_MIN_INTERVAL_SEC:
        update_xp_bar()
        last_xp_bar_refresh_ts = now_perf
        return True
    _schedule_xp_bar_animation()
    return False


def gain_xp(amount):
    """Add XP and handle level ups"""
    global current_xp, level, xp_for_next_level, xp_levelup_flash_until_ts

    current_xp += amount
    trigger_xp_pulse(min(0.9, max(0.15, amount / 8)))
    leveled_up = False

    # Check for level ups
    while current_xp >= xp_for_next_level:
        leveled_up = True
        current_xp -= xp_for_next_level
        level += 1
        xp_for_next_level = calculate_xp_for_level(level)
        rewards = []

        # Reward 1: every level gives cookies.
        cookie_bonus = calculate_level_cookie_bonus(level)
        add_cookies(cookie_bonus)
        rewards.append(
            f"Cookie bonus: +{format_cookies(cookie_bonus)} cookies (dynamic economy scaling)"
        )

        # Reward 2: every 5th level grants a free building.
        if level % 5 == 0:
            reward_tier, reward_qty, reward_nominal_value = _scale_level_building_reward(level)
            if reward_tier and reward_qty > 0:
                economy_state.buildings[reward_tier] = economy_state.buildings.get(reward_tier, 0) + reward_qty
                economy_engine.normalize_state(economy_state)
                reward_building = economy_engine.building_definition(reward_tier) or {"name": reward_tier}
                reward_building_name = get_building_display_name(
                    reward_tier,
                    fallback_name=reward_building.get("name", reward_tier),
                )
                rewards.append(
                    f"Building bonus: +{int(reward_qty)}x {reward_building_name} "
                    f"(value ~{format_cookies(reward_nominal_value)})"
                )

        # Reward 3: every 10th level grants a temporary power burst.
        if level % 10 == 0:
            burst_type = activate_level_burst_reward(level)
            if burst_type == "click":
                rewards.append(f"Burst reward: +50% click gain for {LEVEL_BURST_DURATION_SEC}s")
            else:
                rewards.append(f"Burst reward: +25% CPS for {LEVEL_BURST_DURATION_SEC}s")

        # Reward 4: level 20 grants a free Portal.
        if level == 20:
            reward_tier = "portal"
            economy_state.buildings[reward_tier] = economy_state.buildings.get(reward_tier, 0) + 1
            reward_building = economy_engine.building_definition(reward_tier) or {"name": "Portal"}
            reward_building_name = get_building_display_name(
                reward_tier,
                fallback_name=reward_building.get("name", "Portal"),
            )
            rewards.append(f"Milestone reward: +1 {reward_building_name}")

        # Reward 5: every 20th level after 20, player chooses a milestone reward.
        if level % 20 == 0:
            if level > 20:
                milestone_cookie_bonus = calculate_level20_choice_cookie_bonus(level)
                milestone_choice = choose_level20_reward(level, milestone_cookie_bonus)
                if milestone_choice == "click_upgrade":
                    click_upgrade_levels = calculate_milestone_click_upgrade_levels(level)
                    applied_levels = apply_click_upgrade_scaling(levels=click_upgrade_levels)
                    if applied_levels > 0:
                        rewards.append(
                            f"Milestone choice: +{int(applied_levels)} click levels "
                            f"(multiplier x{format_multiplier(click_multiplier)})"
                        )
                    else:
                        add_cookies(milestone_cookie_bonus)
                        rewards.append(
                            f"Milestone choice fallback: +{format_cookies(milestone_cookie_bonus)} cookies "
                            f"(click upgrade already maxed)"
                        )
                else:
                    add_cookies(milestone_cookie_bonus)
                    rewards.append(f"Milestone choice: +{format_cookies(milestone_cookie_bonus)} cookies")

        reward_preview = "; ".join(rewards)
        play_sfx("level_up")
        notify(f"Level Up! Reached Level {level}. {reward_preview}")
        show_level_reward_popup(level, rewards)
        xp_levelup_flash_until_ts = max(float(xp_levelup_flash_until_ts), time.time() + 1.25)

    request_xp_bar_refresh(force=leveled_up)
    if leveled_up:
        update_display(force_panel_refresh=True)
        schedule_achievement_check(force=True)
        save_game()

def update_xp_bar():
    """Update the XP bar visual"""
    global xp_bar, xp_label, xp_detail_label, level, current_xp, xp_for_next_level
    global xp_pulse_strength, xp_sheen_phase, xp_levelup_flash_until_ts
    global xp_display_progress_ratio, xp_display_level, xp_bar_anim_job
    global xp_last_target_progress_ratio
    global xp_gain_burst_until_ts, xp_gain_burst_strength, xp_gain_burst_from_ratio, xp_gain_burst_to_ratio
    global xp_gain_indicator_strength, xp_gain_indicator_center_ratio, xp_gain_indicator_last_ts

    if xp_bar is None:
        return

    now_ts = time.time()
    # Calculate progress target and smooth the displayed value toward it.
    target_progress_ratio = _target_xp_progress_ratio()
    display_progress_ratio = _clamp01(float(xp_display_progress_ratio))
    current_level = int(max(1, int(level)))
    level_changed = int(xp_display_level) != current_level
    if level_changed:
        xp_gain_burst_strength = 0.0
        xp_gain_burst_until_ts = 0.0
        xp_gain_burst_from_ratio = target_progress_ratio
        xp_gain_burst_to_ratio = target_progress_ratio
        xp_gain_indicator_strength = 0.0
        xp_gain_indicator_center_ratio = float(target_progress_ratio)
        xp_gain_indicator_last_ts = now_ts
    else:
        prior_target_ratio = _clamp01(float(xp_last_target_progress_ratio))
        target_delta = float(target_progress_ratio) - float(prior_target_ratio)
        if target_delta > float(XP_BAR_GAIN_BURST_MIN_DELTA):
            xp_gain_burst_from_ratio = prior_target_ratio
            xp_gain_burst_to_ratio = float(target_progress_ratio)
            xp_gain_burst_strength = _clamp01(0.35 + (target_delta / 0.04))
            xp_gain_burst_until_ts = now_ts + float(XP_BAR_GAIN_BURST_DURATION_SEC)

    if level_changed:
        # Level transitions reset the bar semantics, so snap to avoid backward drift artifacts.
        display_progress_ratio = target_progress_ratio
    else:
        progress_delta = float(target_progress_ratio) - float(display_progress_ratio)
        if progress_delta < 0 and abs(progress_delta) >= float(XP_BAR_SMOOTH_SNAP_DROP_THRESHOLD):
            display_progress_ratio = target_progress_ratio
        elif abs(progress_delta) > float(XP_BAR_SMOOTH_EPSILON):
            step = float(progress_delta) * float(XP_BAR_SMOOTH_EASING)
            min_step = float(XP_BAR_SMOOTH_MIN_STEP) if progress_delta > 0 else -float(XP_BAR_SMOOTH_MIN_STEP)
            if abs(step) < abs(min_step):
                step = min_step
            if progress_delta > 0:
                step = min(step, progress_delta)
            else:
                step = max(step, progress_delta)
            display_progress_ratio += step
        else:
            display_progress_ratio = target_progress_ratio
    xp_display_level = current_level
    xp_last_target_progress_ratio = float(target_progress_ratio)
    xp_display_progress_ratio = _clamp01(display_progress_ratio)
    progress_ratio = float(xp_display_progress_ratio)
    gain_progress_delta = max(0.0, float(target_progress_ratio) - float(progress_ratio))
    gain_time_left = max(0.0, float(xp_gain_burst_until_ts) - now_ts)
    burst_anim_strength = 0.0
    burst_center_ratio = float(progress_ratio)
    burst_span_ratio = 0.0
    if gain_time_left > 0.0 and float(xp_gain_burst_strength) > 0.0:
        burst_progress = 1.0 - _clamp01(gain_time_left / float(max(0.05, XP_BAR_GAIN_BURST_DURATION_SEC)))
        burst_ease = 1.0 - ((1.0 - burst_progress) ** 2)
        burst_center_ratio = _clamp01(
            float(xp_gain_burst_from_ratio)
            + ((float(xp_gain_burst_to_ratio) - float(xp_gain_burst_from_ratio)) * burst_ease)
        )
        burst_span_ratio = abs(float(xp_gain_burst_to_ratio) - float(xp_gain_burst_from_ratio))
    if gain_time_left > 0.0 and float(xp_gain_burst_strength) > 0.0:
        burst_anim_strength = _clamp01(
            float(xp_gain_burst_strength)
            * _clamp01(gain_time_left / float(max(0.05, XP_BAR_GAIN_BURST_DURATION_SEC)))
        )
    gain_anim_strength = max(_clamp01(gain_progress_delta / 0.12), burst_anim_strength)
    dt_sec = float(max(0.0, now_ts - float(xp_gain_indicator_last_ts))) if float(xp_gain_indicator_last_ts) > 0 else (
        float(XP_BAR_ANIMATION_INTERVAL_MS) / 1000.0
    )
    dt_sec = max(0.0, min(0.25, dt_sec))
    xp_gain_indicator_last_ts = now_ts
    target_indicator_strength = float(gain_anim_strength)
    current_indicator_strength = _clamp01(float(xp_gain_indicator_strength))
    strength_rate = (
        float(XP_BAR_GAIN_INDICATOR_ATTACK_PER_SEC)
        if target_indicator_strength >= current_indicator_strength
        else float(XP_BAR_GAIN_INDICATOR_RELEASE_PER_SEC)
    )
    strength_alpha = _clamp01(strength_rate * dt_sec)
    current_indicator_strength = current_indicator_strength + (
        (target_indicator_strength - current_indicator_strength) * strength_alpha
    )
    if current_indicator_strength < 0.001:
        current_indicator_strength = 0.0
    xp_gain_indicator_strength = _clamp01(current_indicator_strength)
    target_indicator_center_ratio = (
        float(burst_center_ratio) if burst_anim_strength > 0.01 else float(target_progress_ratio)
    )
    current_indicator_center_ratio = _clamp01(float(xp_gain_indicator_center_ratio))
    center_alpha = _clamp01(float(XP_BAR_GAIN_INDICATOR_CENTER_LERP_PER_SEC) * dt_sec)
    current_indicator_center_ratio = current_indicator_center_ratio + (
        (target_indicator_center_ratio - current_indicator_center_ratio) * center_alpha
    )
    xp_gain_indicator_center_ratio = _clamp01(current_indicator_center_ratio)
    indicator_strength = _clamp01(float(xp_gain_indicator_strength))
    percentage = progress_ratio * 100
    pulse = _clamp01(xp_pulse_strength)
    level_flash = 0.0
    if float(xp_levelup_flash_until_ts) > 0:
        level_flash = _clamp01((float(xp_levelup_flash_until_ts) - now_ts) / 1.25)

    # Update labels
    xp_label.config(text=f"Level {level}")
    if xp_detail_label is not None:
        xp_detail_label.config(
            text=f"{format_cookies(current_xp)}/{format_cookies(xp_for_next_level)} XP",
            fg=_blend_color("#93c5fd", "#dbeafe", pulse)
        )
    try:
        xp_label.config(fg=_blend_color("#f8fafc", "#ffffff", pulse))
    except Exception:
        pass

    # Keep animation alive only while there is visible interpolation or active XP bar effects.
    needs_progress_anim = abs(float(target_progress_ratio) - float(progress_ratio)) > float(XP_BAR_SMOOTH_EPSILON)
    needs_effect_anim = (pulse > 0.01) or (level_flash > 0.01) or (indicator_strength > 0.01)
    if needs_progress_anim or needs_effect_anim:
        _schedule_xp_bar_animation()
    else:
        try:
            if xp_bar_anim_job is not None:
                root.after_cancel(xp_bar_anim_job)
        except Exception:
            pass
        xp_bar_anim_job = None

    # Clear and redraw the progress bar
    xp_bar.delete("all")

    bar_total_width = max(80, xp_bar.winfo_width())
    bar_total_height = max(20, xp_bar.winfo_height())
    x0, y0 = 2, 2
    x1, y1 = bar_total_width - 2, bar_total_height - 2
    inner_width = max(1, x1 - x0)

    # Track background
    track_outer = _blend_color("#111827", "#1e3a8a", (pulse * 0.55) + (level_flash * 0.2))
    track_inner = _blend_color("#1f2937", "#1d4ed8", (pulse * 0.4) + (level_flash * 0.22))
    track_outline = _blend_color("#334155", "#60a5fa", (pulse * 0.9) + (level_flash * 0.35))
    xp_bar.create_rectangle(0, 0, bar_total_width, bar_total_height, fill=track_outer, outline="")
    xp_bar.create_rectangle(x0, y0, x1, y1, fill=track_inner, outline=track_outline, width=1)

    # Filled progress with a simple gradient made of segments
    fill_width = inner_width * progress_ratio
    if fill_width > 0:
        xp_sheen_phase = (
            float(xp_sheen_phase)
            + 0.028
            + (progress_ratio * 0.013)
            + (level_flash * 0.02)
            + (gain_anim_strength * 0.03)
        ) % 1.0
        segments = 28
        for segment in range(segments):
            seg_start = fill_width * (segment / segments)
            seg_end = fill_width * ((segment + 1) / segments)
            if seg_end - seg_start < 0.8:
                continue
            t = segment / max(1, segments - 1)
            start_color = _blend_color("#22d3ee", "#67e8f9", (pulse * 0.35) + (level_flash * 0.24))
            end_color = _blend_color("#3b82f6", "#60a5fa", (pulse * 0.55) + (level_flash * 0.3))
            r = int(int(start_color[1:3], 16) + (int(end_color[1:3], 16) - int(start_color[1:3], 16)) * t)
            g = int(int(start_color[3:5], 16) + (int(end_color[3:5], 16) - int(start_color[3:5], 16)) * t)
            b = int(int(start_color[5:7], 16) + (int(end_color[5:7], 16) - int(start_color[5:7], 16)) * t)
            color = f"#{r:02x}{g:02x}{b:02x}"
            xp_bar.create_rectangle(x0 + seg_start, y0 + 1, x0 + seg_end, y1 - 1, fill=color, outline=color)

        # Soft highlight near the top of the fill for depth.
        xp_bar.create_line(
            x0 + 1,
            y0 + 2,
            x0 + fill_width - 1,
            y0 + 2,
            fill=_blend_color("#e0f2fe", "#ffffff", pulse)
        )

        # Moving sheen for a smoother, more alive bar.
        sheen_center = (xp_sheen_phase * (fill_width + 56.0)) - 28.0
        sheen_half_width = 18.0 + (8.0 * level_flash)
        for stripe in range(-4, 5):
            stripe_x = x0 + sheen_center + (stripe * (sheen_half_width / 4.0))
            if stripe_x < x0 + 1 or stripe_x > x0 + fill_width - 1:
                continue
            stripe_mix = 1.0 - (abs(stripe) / 5.0)
            stripe_color = _blend_color(
                "#67e8f9",
                "#ffffff",
                (0.22 * stripe_mix) + (0.48 * level_flash),
            )
            xp_bar.create_line(
                stripe_x,
                y0 + 2,
                stripe_x + (2 + (stripe_mix * 3.2)),
                y1 - 2,
                fill=stripe_color,
                width=1,
            )

        # Bright endpoint cap with smooth charge/discharge.
        if indicator_strength > 0.01:
            indicator_center_x = x0 + (float(xp_gain_indicator_center_ratio) * float(inner_width))
            cap_half_width = 2.0 + (6.0 * indicator_strength)
            cap_left = max(x0 + 1, indicator_center_x - cap_half_width)
            cap_right = min(x1 - 1, indicator_center_x + (1.5 + (2.0 * indicator_strength)))
            if cap_right > cap_left:
                cap_fill = _blend_color("#7dd3fc", "#ffffff", 0.42 + (0.48 * indicator_strength))
                cap_outline = _blend_color("#38bdf8", "#ffffff", 0.30 + (0.55 * indicator_strength))
                xp_bar.create_rectangle(
                    cap_left,
                    y0 + 1,
                    cap_right,
                    y1 - 1,
                    fill=cap_fill,
                    outline=cap_outline,
                    width=1,
                )

        # Strong gain trail with smooth charge/discharge, even on tiny XP increments.
        if indicator_strength > 0.01:
            indicator_center_x = x0 + (float(xp_gain_indicator_center_ratio) * float(inner_width))
            delta_px = float(inner_width) * float(max(0.0, burst_span_ratio))
            trail_span = min(
                float(XP_BAR_GAIN_BURST_MAX_PIXELS),
                max(
                    float(XP_BAR_GAIN_BURST_MIN_PIXELS),
                    delta_px + (12.0 * indicator_strength),
                ),
            )
            trail_left = max(x0 + 1, indicator_center_x - trail_span)
            trail_right = min(x1 - 1, indicator_center_x + (2.0 + (5.0 * indicator_strength)))
            if trail_right > trail_left:
                trail_fill = _blend_color("#38bdf8", "#ffffff", 0.38 + (0.48 * indicator_strength))
                trail_outline = _blend_color("#0284c7", "#ffffff", 0.24 + (0.48 * indicator_strength))
                xp_bar.create_rectangle(
                    trail_left,
                    y0 + 1,
                    trail_right,
                    y1 - 1,
                    fill=trail_fill,
                    outline=trail_outline,
                    width=1,
                )
                xp_bar.create_line(
                    trail_right,
                    y0 + 1,
                    trail_right,
                    y1 - 1,
                    fill="#ffffff",
                    width=2,
                )

    # Center percentage text
    xp_bar.create_text(
        bar_total_width / 2,
        bar_total_height / 2,
        text=f"{int(percentage)}%",
        fill=_blend_color("#f8fafc", "#ffffff", pulse),
        font=("Segoe UI", 10, "bold")
    )

    # Soft edge glow on pulse.
    if pulse > 0.02 or level_flash > 0.03:
        glow_color = _blend_color("#60a5fa", "#93c5fd", min(1.0, pulse + (level_flash * 0.6)))
        xp_bar.create_rectangle(1, 1, bar_total_width - 1, bar_total_height - 1, outline=glow_color, width=1)
    try:
        xp_card.config(
            highlightbackground=_blend_color(
                "#1f2937",
                "#60a5fa",
                min(1.0, pulse + (level_flash * 0.7)),
            )
        )
    except Exception:
        pass

def increment_clicks():
    _record_click_sample()
    click_rate_now = get_recent_click_rate()
    if (
        click_rate_now > float(SECRET_AUTOCLICKER_THRESHOLD_CPS)
        and "definitely_not_autoclicker" not in unlocked_achievements
        and "definitely_not_autoclicker" in ACHIEVEMENTS
    ):
        unlock_achievement("definitely_not_autoclicker")
    vfx_quality = get_dynamic_vfx_quality()
    is_crit = random.random() < get_crit_chance()
    update_click_power_state(click_registered=True, is_crit=is_crit)
    crit_mult = get_crit_multiplier() if is_crit else 1.0
    cookie_gain = max(1, int(round(get_effective_click_value() * crit_mult)))
    add_cookies(cookie_gain)
    base_xp_gain = random.randint(2, 5) + (2 if is_crit else 0)
    raw_xp_gain = base_xp_gain * get_xp_gain_multiplier() * CLICK_XP_SOURCE_SCALAR
    xp_gain = int(raw_xp_gain)
    if random.random() < (raw_xp_gain - xp_gain):
        xp_gain += 1
    origin_x, origin_y, side_hint = get_effect_origin()
    origin = (origin_x, origin_y)
    try:
        _queue_click_feedback(
            cookie_gain=cookie_gain,
            is_crit=is_crit,
            origin=origin,
            side_hint=side_hint,
            vfx_quality=vfx_quality,
        )
    except Exception:
        pass
    if is_crit:
        play_sfx("crit")
        try:
            play_crit_flash(origin=origin, side_hint=side_hint)
        except Exception:
            pass
    else:
        play_sfx("click")
    if xp_gain > 0:
        gain_xp(xp_gain)
    _update_cookie_counter_fast()
    schedule_click_ui_refresh()
    schedule_achievement_check()
    schedule_save()

def buy_upgrade():
    buy_upgrade_by_id("click_power")

def offline_upgrade_cost(level_num):
    return economy_engine.next_building_cost("cursor", level_num)

def buy_offline_upgrade():
    buy_building("cursor")

def buy_crit_chance_upgrade():
    buy_upgrade_by_id("crit_chance")

def buy_crit_power_upgrade():
    buy_upgrade_by_id("crit_power")

def buy_xp_boost_upgrade():
    buy_upgrade_by_id("xp_boost")


def _notify_bad_luck_bulk_result(previous_remaining):
    if int(previous_remaining) <= 0:
        return
    if bad_luck_purchases_remaining == int(previous_remaining):
        return
    if bad_luck_purchases_remaining > 0:
        notify(f"💔 Bad Luck remains for {bad_luck_purchases_remaining} purchase(s).")
    else:
        play_sfx("event_bad_luck_end")
        notify("💔 Bad Luck ended. Prices returned to normal.")


def buy_building(tier_id):
    global time_lab_purchase_count, time_lab_ownership_confirmed
    building = economy_engine.building_definition(tier_id)
    if not building:
        notify("Unknown building.")
        return
    building_name = get_building_display_name(tier_id, fallback_name=building.get("name", tier_id))
    owned = economy_state.buildings.get(tier_id, 0)
    max_owned = economy_engine.building_max_owned(tier_id)
    if not economy_engine.building_unlocked(economy_state, tier_id) and owned <= 0:
        notify(
            f"{building_name} unlocks at {format_cookies(building.get('unlock_lifetime', 0))} lifetime cookies."
        )
        return
    remaining_capacity = economy_engine.building_remaining_capacity(economy_state, tier_id)
    if remaining_capacity is not None and remaining_capacity <= 0:
        notify(f"{building_name} is already built ({owned}/{max_owned}).")
        return

    selected_mode = _normalize_buy_mode(buy_mode)
    preview = _preview_building_bulk_plan(tier_id, mode_key=selected_mode, max_preview_steps=1000)
    if not bool(preview.get("can_buy", False)):
        needed = max(1, int(preview.get("missing_cookies", preview.get("first_cost", 1))))
        notify(
            f"Not enough cookies for {_buy_mode_display(selected_mode)} {building_name}. "
            f"Need {format_cookies(needed)} more."
        )
        return

    target_qty = preview.get("target_qty")
    if selected_mode == "max":
        target_qty = None
    else:
        target_qty = int(max(1, target_qty or 1))
    if remaining_capacity is not None:
        if target_qty is None:
            target_qty = int(max(0, remaining_capacity))
        else:
            target_qty = min(int(target_qty), int(max(0, remaining_capacity)))
        if target_qty <= 0:
            notify(f"{building_name} is already built ({owned}/{max_owned}).")
            return

    purchased = 0
    total_spent = 0
    before_passive_cps = float(get_cps())
    safety_limit = 60000 if target_qty is None else max(1, target_qty)
    previous_bad_luck = int(bad_luck_purchases_remaining)
    while purchased < safety_limit:
        if target_qty is not None and purchased >= target_qty:
            break
        current_owned = int(economy_state.buildings.get(tier_id, 0))
        if max_owned is not None and current_owned >= max_owned:
            break
        base_cost = economy_engine.next_building_cost(tier_id, current_owned)
        cost = apply_purchase_price_modifiers(base_cost)
        if clicks < cost:
            break
        if not spend_cookies(cost):
            break
        economy_state.buildings[tier_id] = current_owned + 1
        total_spent += int(cost)
        purchased += 1
        consume_bad_luck_purchase(silent=True)
        if target_qty is None and clicks <= 0:
            break

    if purchased <= 0:
        if max_owned is not None and int(economy_state.buildings.get(tier_id, 0)) >= max_owned:
            notify(f"{building_name} is already built ({max_owned}/{max_owned}).")
            return
        needed = max(1, int(preview.get("first_cost", 1)))
        notify(
            f"Not enough cookies. Need {format_cookies(needed)}. "
            f"You have {format_cookies(clicks)}."
        )
        return

    if target_qty is not None and purchased < target_qty:
        notify(
            f"Partial purchase: bought {purchased}/{target_qty} {building_name} "
            f"for {format_cookies(total_spent)} cookies."
        )

    _notify_bad_luck_bulk_result(previous_bad_luck)
    play_sfx("buy")
    if str(tier_id) == "time_lab" and purchased > 0:
        time_lab_purchase_count = int(max(0, int(time_lab_purchase_count)) + purchased)
        time_lab_ownership_confirmed = True
    sync_legacy_economy_fields()
    after_passive_cps = float(get_cps())
    cps_gain = max(0.0, after_passive_cps - before_passive_cps)
    gain_text = f"+{cps_gain:,.2f} CPS" if cps_gain > 0.004 else ""
    update_display(force_panel_refresh=True)
    _play_purchase_feedback("building", tier_id, gain_text=gain_text, accent="#22c55e")
    schedule_achievement_check(force=True)
    owned_after = int(economy_state.buildings.get(tier_id, 0))
    maxed_suffix = ""
    if max_owned is not None and owned_after >= max_owned:
        maxed_suffix = f" MAXED ({owned_after}/{max_owned})."
    if purchased == 1:
        notify(f"Purchased {building_name} ({owned_after} owned).{maxed_suffix}")
    else:
        notify(
            f"Purchased {purchased}x {building_name} for {format_cookies(total_spent)} cookies "
            f"({owned_after} owned).{maxed_suffix}"
        )
    save_game()


def buy_upgrade_by_id(upgrade_id):
    current_level = _current_upgrade_level(upgrade_id)
    configured_max_level = int(get_upgrade_level_cap(upgrade_id))
    max_level = int(configured_max_level)
    if str(upgrade_id) == "crit_chance":
        max_level = int(_crit_chance_effective_cap_level(configured_max_level))
    if current_level >= max_level:
        if str(upgrade_id) == "crit_chance" and current_level < configured_max_level:
            hard_cap_pct = get_crit_chance_cap(max_level_hint=configured_max_level) * 100.0
            notify(f"Crit chance hard cap reached ({hard_cap_pct:.1f}%).")
        else:
            notify(f"{_upgrade_name(upgrade_id)} maxed ({max_level}/{max_level}).")
        return

    selected_mode = _normalize_buy_mode(buy_mode)
    preview = _preview_upgrade_bulk_plan(upgrade_id, mode_key=selected_mode)
    if not bool(preview.get("can_buy", False)):
        needed = max(1, int(preview.get("missing_cookies", preview.get("first_cost", 1))))
        notify(
            f"Not enough cookies for {_buy_mode_display(selected_mode)} {_upgrade_name(upgrade_id)}. "
            f"Need {format_cookies(needed)} more."
        )
        return

    target_qty = preview.get("target_qty")
    if selected_mode == "max":
        target_qty = None
    else:
        target_qty = int(max(1, target_qty or 1))

    purchased = 0
    total_spent = 0
    before_state = _clone_economy_state()
    previous_bad_luck = int(bad_luck_purchases_remaining)
    while True:
        if target_qty is not None and purchased >= target_qty:
            break
        current_level = _current_upgrade_level(upgrade_id)
        if current_level >= max_level:
            break
        if str(upgrade_id) == "crit_chance" and (not _crit_chance_level_has_effect(current_level)):
            break
        base_cost = economy_engine.next_upgrade_cost(upgrade_id, current_level)
        cost = apply_purchase_price_modifiers(base_cost)
        if clicks < cost:
            break
        if not spend_cookies(cost):
            break

        if upgrade_id == "click_power":
            economy_state.click_upgrade_level += 1
        elif upgrade_id == "crit_chance":
            economy_state.crit_chance_level += 1
        elif upgrade_id == "crit_power":
            economy_state.crit_power_level += 1
        elif upgrade_id == "xp_boost":
            economy_state.xp_boost_level += 1

        total_spent += int(cost)
        purchased += 1
        consume_bad_luck_purchase(silent=True)
        if target_qty is None and clicks <= 0:
            break

    if purchased <= 0:
        if str(upgrade_id) == "crit_chance" and (not _crit_chance_level_has_effect(_current_upgrade_level("crit_chance"))):
            hard_cap_pct = get_crit_chance_cap(max_level_hint=configured_max_level) * 100.0
            notify(f"Crit chance hard cap reached ({hard_cap_pct:.1f}%).")
            return
        needed = max(1, int(preview.get("first_cost", 1)))
        notify(
            f"Not enough cookies. Need {format_cookies(needed)}. "
            f"You have {format_cookies(clicks)}."
        )
        return

    _notify_bad_luck_bulk_result(previous_bad_luck)
    after_state = _clone_economy_state()
    gain_text = ""
    if upgrade_id == "click_power":
        before_mult = float(economy_engine.click_upgrade_multiplier(before_state.click_upgrade_level))
        after_mult = float(economy_engine.click_upgrade_multiplier(after_state.click_upgrade_level))
        delta = max(0.0, after_mult - before_mult)
        if delta > 0.0001:
            gain_text = f"+x{delta:.2f} click"
    elif upgrade_id == "crit_chance":
        before_pct = float(_crit_chance_for_state(before_state) * 100.0)
        after_pct = float(_crit_chance_for_state(after_state) * 100.0)
        delta_pct = max(0.0, after_pct - before_pct)
        if delta_pct > 0.0001:
            gain_text = f"+{delta_pct:.1f}% crit"
    elif upgrade_id == "crit_power":
        before_mult = float(economy_engine.crit_multiplier(before_state))
        after_mult = float(economy_engine.crit_multiplier(after_state))
        delta = max(0.0, after_mult - before_mult)
        if delta > 0.0001:
            gain_text = f"+x{delta:.2f} crit"
    elif upgrade_id == "xp_boost":
        before_mult = float(economy_engine.xp_gain_multiplier(before_state))
        after_mult = float(economy_engine.xp_gain_multiplier(after_state))
        delta_pct = max(0.0, (after_mult - before_mult) * 100.0)
        if delta_pct > 0.0001:
            gain_text = f"+{delta_pct:.1f}% XP"

    if upgrade_id == "click_power":
        if purchased == 1:
            notify(
                f"Click power upgraded: x{economy_engine.click_upgrade_multiplier(economy_state.click_upgrade_level):.2f}"
            )
        else:
            notify(
                f"Upgraded Click Power +{purchased} levels for {format_cookies(total_spent)} cookies "
                f"(now x{economy_engine.click_upgrade_multiplier(economy_state.click_upgrade_level):.2f})."
            )
    elif upgrade_id == "crit_chance":
        if purchased == 1:
            notify(f"Crit chance upgraded: {_crit_chance_for_state(economy_state) * 100:.1f}%")
        else:
            notify(
                f"Upgraded Crit Chance +{purchased} levels for {format_cookies(total_spent)} cookies "
                f"(now {_crit_chance_for_state(economy_state) * 100:.1f}%)."
            )
    elif upgrade_id == "crit_power":
        if purchased == 1:
            notify(f"Crit power upgraded: x{get_crit_multiplier():.2f}")
        else:
            notify(
                f"Upgraded Crit Power +{purchased} levels for {format_cookies(total_spent)} cookies "
                f"(now x{get_crit_multiplier():.2f})."
            )
    elif upgrade_id == "xp_boost":
        if purchased == 1:
            notify(f"XP boost upgraded: x{get_xp_gain_multiplier():.2f}")
        else:
            notify(
                f"Upgraded XP Boost +{purchased} levels for {format_cookies(total_spent)} cookies "
                f"(now x{get_xp_gain_multiplier():.2f})."
            )

    play_sfx("buy")
    sync_legacy_economy_fields()
    update_display(force_panel_refresh=True)
    _play_purchase_feedback("upgrade", upgrade_id, gain_text=gain_text, accent="#22c55e")
    schedule_achievement_check(force=True)
    save_game()


def buy_prestige_shop_upgrade(upgrade_id):
    cfg = PRESTIGE_SHOP_UPGRADES.get(str(upgrade_id))
    if not cfg:
        notify("Unknown prestige upgrade.")
        return False
    _normalize_prestige_shop_state()

    level = get_prestige_shop_level(upgrade_id)
    max_level = max(0, int(cfg.get("max_level", 0)))
    if level >= max_level:
        notify(f"{cfg.get('name', 'Upgrade')} is already maxed.")
        return False

    cost = int(prestige_shop_upgrade_cost(upgrade_id, level=level))
    available = int(get_prestige_points_available())
    if available < cost:
        notify(
            f"Not enough PPs for {cfg.get('name', 'upgrade')}. "
            f"Need {format_pp(cost)}, you have {format_pp(available)}."
        )
        return False

    economy_state.prestige_spent_points = int(max(0, int(economy_state.prestige_spent_points)) + cost)
    economy_state.prestige_shop_levels[str(upgrade_id)] = int(level + 1)
    _normalize_prestige_shop_state()
    sync_legacy_economy_fields()
    update_display(force_panel_refresh=True)
    schedule_achievement_check(force=True)
    save_game()

    label = str(cfg.get("name", "Prestige upgrade"))
    if str(cfg.get("kind", "multiplier")) == "level_cap_bonus":
        cap_step = max(0, int(cfg.get("cap_step", 0)))
        next_bonus = get_prestige_upgrade_level_cap_bonus()
        notify(
            f"{cfg.get('icon', '✨')} {label} upgraded to Lv {level + 1}. "
            f"Upgrade caps increased (now +{next_bonus} total levels)."
        )
    elif str(upgrade_id) == "offline_multiplier":
        current_offline = get_offline_earnings_multiplier()
        notify(
            f"{cfg.get('icon', '✨')} {label} upgraded to Lv {level + 1}. "
            f"Offline earnings are now {_format_offline_multiplier_label(current_offline)}."
        )
    elif str(upgrade_id) == "xp_boost_prestige":
        total_xp = get_xp_gain_multiplier()
        notify(
            f"{cfg.get('icon', '✨')} {label} upgraded to Lv {level + 1}. "
            f"Total XP gain is now x{total_xp:.2f}."
        )
    elif str(upgrade_id) == "global_discount":
        discount_pct = max(0.0, (1.0 - get_prestige_discount_multiplier()) * 100.0)
        notify(
            f"{cfg.get('icon', '✨')} {label} upgraded to Lv {level + 1}. "
            f"Prices are now {discount_pct:.0f}% cheaper."
        )
    elif str(upgrade_id) == "prestige_gain_bonus":
        next_mult = get_prestige_points_gain_multiplier()
        notify(
            f"{cfg.get('icon', '✨')} {label} upgraded to Lv {level + 1}. "
            f"Prestige reset gain is now x{next_mult:.2f}."
        )
    elif str(upgrade_id) == "friendship_upgrade":
        max_pct = max(0.0, min(100.0, float(cfg.get("max_chance", 0.55)) * 100.0))
        merchant_pct = max(0.0, min(100.0, get_merchant_win_chance() * 100.0))
        notify(
            f"{cfg.get('icon', '✨')} {label} upgraded to Lv {level + 1}. "
            f"Merchant win chance is now {merchant_pct:.0f}% (cap {max_pct:.0f}%)."
        )
    else:
        next_mult = get_prestige_shop_multiplier(upgrade_id)
        step_pct = float(cfg.get("step", 0.0)) * 100.0
        notify(
            f"{cfg.get('icon', '✨')} {label} upgraded to Lv {level + 1}. "
            f"+{step_pct:.0f}% per level (now x{next_mult:.2f})."
        )
    return True


def buy_chrono_shop_upgrade(upgrade_id):
    cfg = CHRONO_SHOP_UPGRADES.get(str(upgrade_id))
    if not cfg:
        notify("Unknown Chrono upgrade.")
        return False
    _normalize_chrono_shop_state()

    level = get_chrono_shop_level(upgrade_id)
    max_level = max(0, int(cfg.get("max_level", 0)))
    if level >= max_level:
        notify(f"{cfg.get('name', 'Upgrade')} is already maxed.")
        return False

    cost = int(chrono_shop_upgrade_cost(upgrade_id, level=level))
    available = int(max(0, chrono_shards))
    if available < cost:
        notify(
            f"Not enough Chrono Shards for {cfg.get('name', 'upgrade')}. "
            f"Need {format_chrono_shards(cost)}, you have {format_chrono_shards(available)}."
        )
        return False

    if not spend_chrono_shards(cost):
        return False
    chrono_shop_levels[str(upgrade_id)] = int(level + 1)
    _normalize_chrono_shop_state()
    update_display(force_panel_refresh=True)
    schedule_achievement_check(force=True)
    schedule_save(800)

    icon = str(cfg.get("icon", "⏳"))
    name = str(cfg.get("name", "Chrono upgrade"))
    if str(upgrade_id) == "shard_magnet":
        mult = get_chrono_shop_multiplier("shard_magnet")
        notify(
            f"{icon} {name} upgraded to Lv {level + 1}. "
            f"Rift shard rewards now x{mult:.2f}."
        )
    elif str(upgrade_id) == "rift_forge":
        mult = get_chrono_shop_multiplier("rift_forge")
        notify(
            f"{icon} {name} upgraded to Lv {level + 1}. "
            f"Paradox passive CPS now x{mult:.2f}."
        )
    elif str(upgrade_id) == "phase_tapper":
        mult = get_chrono_shop_multiplier("phase_tapper")
        notify(
            f"{icon} {name} upgraded to Lv {level + 1}. "
            f"Paradox click value now x{mult:.2f}."
        )
    elif str(upgrade_id) == "anomaly_brain":
        mult = get_chrono_shop_multiplier("anomaly_brain")
        notify(
            f"{icon} {name} upgraded to Lv {level + 1}. "
            f"Paradox XP gain now x{mult:.2f}."
        )
    elif str(upgrade_id) == "rift_beacon":
        scale = get_rift_event_delay_scale()
        notify(
            f"{icon} {name} upgraded to Lv {level + 1}. "
            f"Rift Events now trigger {((1.0 - scale) * 100.0):.0f}% faster."
        )
        if _active_dimension_id() == CHRONO_RIFT_ID:
            schedule_rift_event()
    else:
        step_pct = float(cfg.get("step", 0.0)) * 100.0
        notify(
            f"{icon} {name} upgraded to Lv {level + 1}. "
            f"+{step_pct:.0f}% per level."
        )
    return True


def _next_prestige_threshold(points_now):
    """Return (target_lifetime_cookies, target_total_points)."""
    target_points = max(1, int(points_now) + 1)
    prestige_cfg = economy_engine.config.raw.get("prestige", {})
    p0 = max(1.0, float(prestige_cfg.get("p0", 250000.0)))
    alpha = max(0.05, float(prestige_cfg.get("alpha", 0.55)))
    try:
        target_lifetime = int(math.ceil(p0 * (float(target_points) ** (1.0 / alpha))))
    except Exception:
        target_lifetime = int(math.ceil(p0))
    return max(0, target_lifetime), target_points


def _perform_prestige_reset():
    global economy_state, passive_cps_buffer, level, current_xp, xp_for_next_level
    global level_click_burst_until_ts, level_cps_burst_until_ts
    global momentum_value, momentum_last_update_ts, momentum_last_click_ts

    projection = get_projected_prestige_gain_with_shop_bonus(economy_state)
    boosted_gain = max(0, int(projection.get("gain_points", 0)))
    base_gain = max(0, int(projection.get("base_gain_points", boosted_gain)))
    bonus_gain = max(0, boosted_gain - base_gain)
    gain_multiplier = max(1.0, float(projection.get("gain_multiplier", 1.0)))

    economy_state = economy_engine.apply_prestige_reset(economy_state)
    if bonus_gain > 0:
        economy_state.prestige_points = int(max(0, int(economy_state.prestige_points)) + bonus_gain)
    passive_cps_buffer = 0.0
    passive_income_accumulator.set_fractional_buffer(0.0)
    passive_income_accumulator.reset()
    click_rate_tracker.reset()
    level = 1
    current_xp = 0
    xp_for_next_level = calculate_xp_for_level(level)
    level_click_burst_until_ts = 0.0
    level_cps_burst_until_ts = 0.0
    momentum_value = 0.0
    momentum_last_update_ts = time.time()
    momentum_last_click_ts = momentum_last_update_ts
    sync_legacy_economy_fields()
    update_xp_bar()
    update_display(force_panel_refresh=True)
    save_game()
    if bonus_gain > 0:
        notify(
            f"Prestige complete: +{format_pp(boosted_gain)} "
            f"({format_pp(base_gain)} base + {format_pp(bonus_gain)} bonus, x{gain_multiplier:.2f}). "
            f"Total PP: {format_pp(int(economy_state.prestige_points))}."
        )
    else:
        notify(
            f"Prestige complete. Total PP: {format_pp(economy_state.prestige_points)} "
            f"(x{economy_engine.prestige_multiplier(economy_state.prestige_points):.2f})."
        )
    return True


def prestige_reset(parent=None, skip_confirmation=False):
    projection = get_projected_prestige_gain_with_shop_bonus(economy_state)
    gain_points = int(projection.get("gain_points", 0))
    if gain_points <= 0:
        notify("No PP available yet.")
        return False

    if not skip_confirmation:
        prompt = (
            f"Prestige now for +{format_pp(gain_points)}?\n\n"
            f"Current multiplier: x{projection['current_multiplier']:.2f}\n"
            f"After reset: x{projection['post_reset_multiplier']:.2f}\n"
            f"Gain: +{projection['gain_percent']:.1f}%\n\n"
            "This will reset cookies, buildings, and upgrades."
        )
        try:
            confirmed = ask_themed_yes_no(
                "Prestige Reset",
                prompt,
                parent=(parent if parent is not None else root),
                yes_text="Reset",
                no_text="Cancel",
                icon="🌀",
                accent="#8b5cf6",
            )
        except Exception:
            confirmed = False
        if not confirmed:
            return False

    return _perform_prestige_reset()


def open_prestige_menu():
    menu = tk.Toplevel(root)
    apply_standard_modal_shell(menu)
    menu.title("Prestige")
    menu.transient(root)
    menu.resizable(True, True)
    menu.minsize(900, 700)

    card = tk.Frame(
        menu,
        bg=MODAL_CARD_BG,
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground=MODAL_BORDER,
    )
    card.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

    tk.Frame(card, bg="#8b5cf6", height=4).pack(fill=tk.X, side=tk.TOP)

    header = tk.Frame(card, bg=MODAL_CARD_BG)
    header.pack(fill=tk.X, padx=14, pady=(10, 6))
    tk.Label(
        header,
        text="🌀",
        font=("Segoe UI Emoji", 18),
        bg=MODAL_CARD_BG,
        fg=MODAL_TEXT,
    ).pack(side=tk.LEFT)
    tk.Label(
        header,
        text="Prestige",
        font=("Segoe UI", 13, "bold"),
        bg=MODAL_CARD_BG,
        fg=MODAL_TEXT,
        anchor="w",
    ).pack(side=tk.LEFT, padx=(8, 0))

    reset_btn_text = tk.StringVar(value="Prestige Now")
    tk.Label(
        card,
        text="Reset your run for permanent power, then spend PPs on lasting upgrades.",
        font=("Segoe UI", 9),
        bg=MODAL_CARD_BG,
        fg=MODAL_TEXT_MUTED,
        justify=tk.LEFT,
        anchor="w",
        wraplength=760,
    ).pack(fill=tk.X, padx=14, pady=(0, 8))

    points_info_var = tk.StringVar(value="")
    tk.Label(
        card,
        textvariable=points_info_var,
        font=("Segoe UI", 10, "bold"),
        bg=MODAL_CARD_BG,
        fg="#14b8a6",
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=14, pady=(0, 8))

    status_hint_var = tk.StringVar(value="")
    status_hint_label = tk.Label(
        card,
        textvariable=status_hint_var,
        font=("Segoe UI", 9, "bold"),
        bg=MODAL_CARD_BG,
        fg="#cbd5e1",
        anchor="w",
    )
    status_hint_label.pack(fill=tk.X, padx=14, pady=(0, 8))

    stats_row = tk.Frame(card, bg=MODAL_CARD_BG)
    stats_row.pack(fill=tk.X, padx=14, pady=(0, 10))
    stats_row.grid_columnconfigure(0, weight=1)
    stats_row.grid_columnconfigure(1, weight=1)

    current_frame = tk.Frame(
        stats_row,
        bg="#1f2937",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#334155",
    )
    current_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
    after_frame = tk.Frame(
        stats_row,
        bg="#312e81",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#6366f1",
    )
    after_frame.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

    current_points_var = tk.StringVar(value="")
    current_mult_var = tk.StringVar(value="")
    after_mult_var = tk.StringVar(value="")
    after_gain_var = tk.StringVar(value="")

    def _add_info_rows(frame, title, title_fg, rows):
        tk.Label(
            frame,
            text=title,
            font=("Segoe UI", 10, "bold"),
            bg=frame.cget("bg"),
            fg=title_fg,
            anchor="w",
        ).pack(fill=tk.X, padx=10, pady=(8, 4))
        for row_var in rows:
            tk.Label(
                frame,
                textvariable=row_var,
                font=("Segoe UI", 9),
                bg=frame.cget("bg"),
                fg="#e2e8f0",
                anchor="w",
            ).pack(fill=tk.X, padx=10, pady=1)

    _add_info_rows(
        current_frame,
        "Now",
        "#bfdbfe",
        [current_points_var, current_mult_var],
    )
    _add_info_rows(
        after_frame,
        "If You Reset",
        "#c4b5fd",
        [after_gain_var, after_mult_var],
    )

    progress_text_var = tk.StringVar(value="")
    tk.Label(
        card,
        textvariable=progress_text_var,
        font=("Segoe UI", 9),
        bg=MODAL_CARD_BG,
        fg="#cbd5e1",
        anchor="w",
    ).pack(fill=tk.X, padx=14, pady=(0, 4))

    progress_canvas = tk.Canvas(
        card,
        height=16,
        bg="#0f172a",
        highlightthickness=1,
        highlightbackground="#334155",
        borderwidth=0,
    )
    progress_canvas.pack(fill=tk.X, padx=14, pady=(0, 10))
    progress_fill_id = progress_canvas.create_rectangle(1, 1, 1, 15, fill="#8b5cf6", outline="")

    shop_card = tk.Frame(
        card,
        bg="#111827",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#1f2937",
    )
    shop_card.pack(fill=tk.X, padx=14, pady=(0, 10))

    tk.Label(
        shop_card,
        text="Permanent Upgrades",
        font=("Segoe UI", 10, "bold"),
        bg="#111827",
        fg="#bfdbfe",
        anchor="w",
    ).pack(fill=tk.X, padx=10, pady=(8, 6))
    shop_scroll_container = tk.Frame(shop_card, bg="#111827", height=300)
    shop_scroll_container.pack(fill=tk.X, padx=10, pady=(0, 10))
    shop_scroll_container.pack_propagate(False)

    shop_canvas = tk.Canvas(
        shop_scroll_container,
        bg="#111827",
        highlightthickness=0,
        borderwidth=0,
    )
    shop_scrollbar = ttk.Scrollbar(shop_scroll_container, orient="vertical", command=shop_canvas.yview)
    shop_canvas.configure(yscrollcommand=shop_scrollbar.set)
    shop_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    shop_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    shop_list_frame = tk.Frame(shop_canvas, bg="#111827")
    shop_window_id = shop_canvas.create_window((0, 0), window=shop_list_frame, anchor="nw")

    def _refresh_shop_scroll_region(_event=None):
        try:
            shop_canvas.configure(scrollregion=shop_canvas.bbox("all"))
            shop_canvas.itemconfigure(shop_window_id, width=max(1, int(shop_canvas.winfo_width())))
        except Exception:
            pass

    def _on_shop_mousewheel(event):
        steps = _mousewheel_steps_from_event(event)
        if steps != 0:
            try:
                shop_canvas.yview_scroll(steps, "units")
            except Exception:
                pass
        return "break"

    shop_list_frame.bind("<Configure>", _refresh_shop_scroll_region, add="+")
    shop_canvas.bind("<Configure>", _refresh_shop_scroll_region, add="+")
    shop_canvas.bind("<Enter>", lambda _event: shop_canvas.bind_all("<MouseWheel>", _on_shop_mousewheel), add="+")
    shop_canvas.bind("<Leave>", lambda _event: shop_canvas.unbind_all("<MouseWheel>"), add="+")
    shop_canvas.bind("<Enter>", lambda _event: shop_canvas.bind_all("<Button-4>", _on_shop_mousewheel), add="+")
    shop_canvas.bind("<Enter>", lambda _event: shop_canvas.bind_all("<Button-5>", _on_shop_mousewheel), add="+")
    shop_canvas.bind("<Leave>", lambda _event: shop_canvas.unbind_all("<Button-4>"), add="+")
    shop_canvas.bind("<Leave>", lambda _event: shop_canvas.unbind_all("<Button-5>"), add="+")

    shop_level_vars = {}
    shop_effect_vars = {}
    shop_cost_vars = {}
    shop_buttons = {}

    def _create_shop_row(upgrade_id, cfg, accent_color):
        row = tk.Frame(
            shop_list_frame,
            bg="#1f2937",
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=accent_color,
        )
        row.pack(fill=tk.X, pady=(0, 8))

        header_row = tk.Frame(row, bg="#1f2937")
        header_row.pack(fill=tk.X, padx=10, pady=(8, 2))

        tk.Label(
            header_row,
            text=f"{cfg.get('icon', '✨')} {cfg.get('name', upgrade_id)}",
            font=("Segoe UI", 10, "bold"),
            bg="#1f2937",
            fg="#e2e8f0",
            anchor="w",
        ).pack(side=tk.LEFT)

        level_var = tk.StringVar(value="")
        shop_level_vars[upgrade_id] = level_var
        tk.Label(
            header_row,
            textvariable=level_var,
            font=("Segoe UI", 9, "bold"),
            bg="#1f2937",
            fg="#c4b5fd",
            anchor="e",
        ).pack(side=tk.RIGHT)

        effect_var = tk.StringVar(value="")
        shop_effect_vars[upgrade_id] = effect_var
        tk.Label(
            row,
            textvariable=effect_var,
            font=("Segoe UI", 9),
            bg="#1f2937",
            fg="#93c5fd",
            justify=tk.LEFT,
            anchor="w",
            wraplength=760,
        ).pack(fill=tk.X, padx=10, pady=(0, 6))

        cost_var = tk.StringVar(value="")
        shop_cost_vars[upgrade_id] = cost_var
        footer_row = tk.Frame(row, bg="#1f2937")
        footer_row.pack(fill=tk.X, padx=10, pady=(0, 8))
        tk.Label(
            footer_row,
            textvariable=cost_var,
            font=("Segoe UI", 9, "bold"),
            bg="#1f2937",
            fg="#fef08a",
            justify=tk.LEFT,
            anchor="w",
        ).pack(side=tk.LEFT)

        buy_btn = tk.Button(footer_row, text="Buy", width=14)
        style_action_button(buy_btn, normal_bg="#dcfce7", hover_bg="#bbf7d0")
        buy_btn.pack(side=tk.RIGHT)
        shop_buttons[upgrade_id] = buy_btn

    _create_shop_row("offline_multiplier", PRESTIGE_SHOP_UPGRADES["offline_multiplier"], "#0ea5e9")
    _create_shop_row("upgrade_level_cap", PRESTIGE_SHOP_UPGRADES["upgrade_level_cap"], "#8b5cf6")
    _create_shop_row("xp_boost_prestige", PRESTIGE_SHOP_UPGRADES["xp_boost_prestige"], "#22c55e")
    _create_shop_row("global_discount", PRESTIGE_SHOP_UPGRADES["global_discount"], "#f59e0b")
    _create_shop_row("prestige_gain_bonus", PRESTIGE_SHOP_UPGRADES["prestige_gain_bonus"], "#eab308")
    _create_shop_row("friendship_upgrade", PRESTIGE_SHOP_UPGRADES["friendship_upgrade"], "#14b8a6")

    button_row = tk.Frame(card, bg=MODAL_CARD_BG)
    button_row.pack(fill=tk.X, padx=14, pady=(0, 12))

    reset_button = tk.Button(
        button_row,
        textvariable=reset_btn_text,
        width=24,
    )
    style_action_button(reset_button, normal_bg="#ddd6fe", hover_bg="#c4b5fd")
    reset_button.pack(side=tk.RIGHT)

    close_button = tk.Button(button_row, text="Close", width=UI_BUTTON_WIDTH_STANDARD)
    style_action_button(close_button, normal_bg="#e2e8f0", hover_bg="#cbd5e1")
    close_button.pack(side=tk.RIGHT, padx=(0, 8))

    refresh_job = {"id": None}

    def refresh_prestige_view():
        if menu is None or not menu.winfo_exists():
            refresh_job["id"] = None
            return

        projection = get_projected_prestige_gain_with_shop_bonus(economy_state)
        gain_points = int(projection.get("gain_points", 0))
        current_points = int(economy_state.prestige_points)
        spent_points = int(max(0, getattr(economy_state, "prestige_spent_points", 0)))
        available_points = int(get_prestige_points_available())
        lifetime = max(0, int(economy_state.lifetime_cookies))
        current_resets = max(0, int(economy_state.prestige_resets))

        current_points_var.set(
            f"PP: {format_pp(current_points)} total | {format_pp(available_points)} available"
        )
        current_mult_var.set(f"Current multiplier: x{projection['current_multiplier']:.2f}")
        points_info_var.set(
            f"Spent: {format_pp(spent_points)} | Resets: {format_cookies(current_resets)}"
        )

        after_mult_var.set(
            f"After reset: x{projection['post_reset_multiplier']:.2f} (+{projection['gain_percent']:.1f}% power)"
        )
        after_gain_var.set(
            f"Reset gain: +{format_pp(gain_points)} "
            f"(base {format_pp(int(projection.get('base_gain_points', gain_points)))})"
        )

        next_target_lifetime, next_target_points = _next_prestige_threshold(current_points)
        remaining = max(0, next_target_lifetime - lifetime)
        progress_ratio = 1.0 if next_target_lifetime <= 0 else min(1.0, lifetime / float(next_target_lifetime))
        progress_text_var.set(
            f"Next PP at {format_cookies(next_target_lifetime)} lifetime cookies | "
            f"{format_cookies(remaining)} to go"
        )

        try:
            progress_canvas.update_idletasks()
            canvas_w = max(2, int(progress_canvas.winfo_width()))
            canvas_h = max(2, int(progress_canvas.winfo_height()))
            fill_w = max(1, int((canvas_w - 2) * progress_ratio))
            progress_canvas.coords(progress_fill_id, 1, 1, 1 + fill_w, canvas_h - 1)
        except Exception:
            pass

        for upgrade_id in (
            "offline_multiplier",
            "upgrade_level_cap",
            "xp_boost_prestige",
            "global_discount",
            "prestige_gain_bonus",
            "friendship_upgrade",
        ):
            cfg = PRESTIGE_SHOP_UPGRADES.get(upgrade_id, {})
            level = int(get_prestige_shop_level(upgrade_id))
            max_level = max(0, int(cfg.get("max_level", 0)))
            shop_level_vars[upgrade_id].set(f"Lv {level}/{max_level}")

            if level >= max_level:
                if upgrade_id == "offline_multiplier":
                    current_offline = get_offline_earnings_multiplier()
                    shop_effect_vars[upgrade_id].set(
                        f"Offline: {_format_offline_multiplier_label(current_offline)} (MAX)"
                    )
                elif upgrade_id == "upgrade_level_cap":
                    cap_bonus = get_prestige_upgrade_level_cap_bonus()
                    shop_effect_vars[upgrade_id].set(
                        f"Upgrade caps: +{cap_bonus} levels (MAX)"
                    )
                else:
                    if upgrade_id == "xp_boost_prestige":
                        shop_effect_vars[upgrade_id].set(
                            f"XP gain: x{get_xp_gain_multiplier():.2f} (MAX)"
                        )
                    elif upgrade_id == "global_discount":
                        shop_effect_vars[upgrade_id].set(
                            f"Prices: {(1.0 - get_prestige_discount_multiplier()) * 100.0:.0f}% cheaper (MAX)"
                        )
                    elif upgrade_id == "friendship_upgrade":
                        merchant_pct = max(0.0, min(100.0, get_merchant_win_chance() * 100.0))
                        shop_effect_vars[upgrade_id].set(
                            f"Merchant win: {merchant_pct:.0f}% (MAX)"
                        )
                    else:
                        shop_effect_vars[upgrade_id].set(
                            f"Reset gain: x{get_prestige_points_gain_multiplier():.2f} (MAX)"
                        )
                shop_cost_vars[upgrade_id].set("MAX")
                try:
                    shop_buttons[upgrade_id].config(text="MAX", state="disabled")
                except Exception:
                    pass
            else:
                cost = int(prestige_shop_upgrade_cost(upgrade_id, level=level))
                if upgrade_id == "offline_multiplier":
                    current_offline = get_offline_earnings_multiplier()
                    next_level = min(max_level, level + 1)
                    next_offline = max(
                        0.0,
                        min(
                            1.0,
                            float(OFFLINE_EARNINGS_MULTIPLIER) + (float(cfg.get("step", 0.0)) * next_level),
                        ),
                    )
                    shop_effect_vars[upgrade_id].set(
                        f"Offline: {_format_offline_multiplier_label(current_offline)} -> "
                        f"{_format_offline_multiplier_label(next_offline)}"
                    )
                elif upgrade_id == "upgrade_level_cap":
                    cap_step = max(0, int(cfg.get("cap_step", 0)))
                    current_bonus = get_prestige_upgrade_level_cap_bonus()
                    next_bonus = current_bonus + cap_step
                    shop_effect_vars[upgrade_id].set(
                        f"Cap bonus: +{current_bonus} -> +{next_bonus} levels"
                    )
                else:
                    step = float(cfg.get("step", 0.0))
                    if upgrade_id == "xp_boost_prestige":
                        prestige_mult_now = get_prestige_shop_multiplier(upgrade_id)
                        prestige_mult_next = 1.0 + (step * min(max_level, level + 1))
                        base_xp = float(economy_engine.xp_gain_multiplier(economy_state))
                        current_total = base_xp * prestige_mult_now
                        next_total = base_xp * prestige_mult_next
                        shop_effect_vars[upgrade_id].set(
                            f"XP gain: x{current_total:.2f} -> x{next_total:.2f}"
                        )
                    elif upgrade_id == "global_discount":
                        current_discount = max(0.0, (1.0 - get_prestige_discount_multiplier()) * 100.0)
                        next_discount = min(75.0, current_discount + (step * 100.0))
                        shop_effect_vars[upgrade_id].set(
                            f"Discount: {current_discount:.0f}% -> {next_discount:.0f}%"
                        )
                    elif upgrade_id == "friendship_upgrade":
                        base_win = max(0.0, min(1.0, float(MERCHANT_WIN_CHANCE)))
                        max_win = max(0.0, min(1.0, float(cfg.get("max_chance", 0.55))))
                        current_win = get_merchant_win_chance()
                        next_level = min(max_level, level + 1)
                        next_win = max(0.0, min(max_win, base_win + (step * next_level)))
                        shop_effect_vars[upgrade_id].set(
                            f"Merchant win: {current_win * 100.0:.0f}% -> {next_win * 100.0:.0f}% "
                            f"(cap {max_win * 100.0:.0f}%)"
                        )
                    else:
                        current_gain = get_prestige_points_gain_multiplier()
                        next_gain = 1.0 + (step * min(max_level, level + 1))
                        shop_effect_vars[upgrade_id].set(
                            f"Reset gain: x{current_gain:.2f} -> x{next_gain:.2f}"
                        )
                shop_cost_vars[upgrade_id].set(f"Cost: {format_pp(cost)}")
                can_afford = available_points >= cost
                btn_text = f"Buy ({cost})"
                try:
                    shop_buttons[upgrade_id].config(
                        text=btn_text,
                        state=("normal" if can_afford else "disabled"),
                    )
                except Exception:
                    pass

        if gain_points <= 0:
            status_hint_var.set(
                f"Need {format_cookies(remaining)} more lifetime cookies to earn the next PP."
            )
            status_hint_label.config(fg="#cbd5e1")
            reset_btn_text.set("Prestige Not Ready")
            reset_button.config(state="disabled")
        else:
            if bool(projection.get("recommended_now", False)):
                status_hint_var.set("Great timing: strong reset value with quick recovery.")
                status_hint_label.config(fg="#86efac")
            elif float(projection.get("gain_factor", 1.0)) < 1.5:
                status_hint_var.set("Reset is available, but waiting can increase value.")
                status_hint_label.config(fg="#fde68a")
            else:
                status_hint_var.set("Big reset available for a major power spike.")
                status_hint_label.config(fg="#c4b5fd")
            reset_btn_text.set(f"Prestige Now (+{format_pp(gain_points)})")
            reset_button.config(state="normal")

        refresh_job["id"] = menu.after(350, refresh_prestige_view)

    def on_prestige_clicked():
        projection = get_projected_prestige_gain_with_shop_bonus(economy_state)
        gain_points = int(projection.get("gain_points", 0))
        if gain_points <= 0:
            notify("No PP available yet.")
            return
        if not prestige_reset(parent=menu):
            return
        try:
            menu.destroy()
        except Exception:
            pass

    def on_shop_buy(upgrade_id):
        if not buy_prestige_shop_upgrade(upgrade_id):
            return
        if refresh_job["id"] is not None:
            try:
                menu.after_cancel(refresh_job["id"])
            except Exception:
                pass
            refresh_job["id"] = None
        refresh_prestige_view()

    def on_close():
        if refresh_job["id"] is not None:
            try:
                menu.after_cancel(refresh_job["id"])
            except Exception:
                pass
            refresh_job["id"] = None
        try:
            menu.destroy()
        except Exception:
            pass

    def on_escape(_event=None):
        on_close()
        return "break"

    for _shop_upgrade_id, _shop_button in shop_buttons.items():
        _shop_button.config(command=lambda uid=_shop_upgrade_id: on_shop_buy(uid))

    reset_button.config(command=on_prestige_clicked)
    close_button.config(command=on_close)
    menu.protocol("WM_DELETE_WINDOW", on_close)
    _bind_modal_shortcuts(menu, close_action=on_close, default_button=reset_button, focus_widget=reset_button)

    _center_toplevel_to_parent(menu, 920, 760, parent=root)
    refresh_prestige_view()
    auto_fit_toplevel_to_content(menu, min_width=920, min_height=760)
    try:
        menu.grab_set()
    except Exception:
        pass
    try:
        menu.focus_force()
    except Exception:
        pass

def _star_polygon(cx, cy, outer_radius, inner_radius, points=5, rotation_degrees=-90):
    vertices = []
    step = 180.0 / points
    for i in range(points * 2):
        angle = math.radians(rotation_degrees + (i * step))
        radius = outer_radius if i % 2 == 0 else inner_radius
        x = cx + (math.cos(angle) * radius)
        y = cy + (math.sin(angle) * radius)
        vertices.append((x, y))
    return vertices

def _create_upgrade_icon_image(icon_key, size=24):
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    if icon_key == "click":
        draw.ellipse((2, 7, 14, 19), fill="#d08a2a", outline="#7a4a17", width=2)
        draw.ellipse((5, 9, 7, 11), fill="#7a4a17")
        draw.ellipse((9, 12, 11, 14), fill="#7a4a17")
        draw.polygon(_star_polygon(18, 6, 4, 2, points=4, rotation_degrees=-45), fill="#fde047", outline="#ca8a04")
        draw.polygon(
            ((13, 11), (20, 15), (17, 15), (18, 21), (16, 22), (15, 16), (12, 18)),
            fill="#38bdf8",
            outline="#0c4a6e"
        )
    elif icon_key == "offline":
        draw.ellipse((3, 3, 18, 18), fill="#e2e8f0", outline="#334155", width=2)
        draw.line((10, 10, 10, 6), fill="#0f172a", width=2)
        draw.line((10, 10, 14, 12), fill="#0f172a", width=2)
        draw.ellipse((14, 14, 22, 22), fill="#fde68a", outline="#a16207", width=1)
        draw.ellipse((17, 14, 24, 21), fill=(0, 0, 0, 0))
    elif icon_key == "crit_chance":
        draw.ellipse((3, 3, 20, 20), outline="#dc2626", width=2)
        draw.ellipse((7, 7, 16, 16), outline="#fb7185", width=2)
        draw.line((11, 2, 11, 7), fill="#dc2626", width=2)
        draw.line((11, 16, 11, 21), fill="#dc2626", width=2)
        draw.line((2, 11, 7, 11), fill="#dc2626", width=2)
        draw.line((16, 11, 21, 11), fill="#dc2626", width=2)
        draw.polygon(_star_polygon(11, 11, 3.0, 1.4), fill="#fef08a", outline="#b45309")
    elif icon_key == "crit_power":
        draw.polygon(_star_polygon(11, 11, 9.5, 4.4, points=8), fill="#fb923c", outline="#b91c1c")
        draw.ellipse((8, 8, 14, 14), fill="#fde68a", outline="#b45309", width=1)
        draw.polygon(((12, 4), (9, 11), (12, 11), (10, 19), (16, 10), (12, 10)), fill="#facc15", outline="#a16207")
    elif icon_key == "xp_boost":
        draw.rectangle((3, 16, 20, 21), fill="#cbd5e1", outline="#64748b", width=1)
        draw.rectangle((4, 17, 15, 20), fill="#38bdf8")
        draw.polygon(((11, 3), (6, 10), (9, 10), (9, 15), (13, 15), (13, 10), (16, 10)), fill="#22c55e", outline="#166534")
        draw.polygon(_star_polygon(18, 6, 3.0, 1.2, points=4, rotation_degrees=-45), fill="#fef08a", outline="#ca8a04")

    return image

def build_upgrade_icons(size=24):
    global upgrade_icons
    icons = {}
    for icon_key in ("click", "offline", "crit_chance", "crit_power", "xp_boost"):
        image = _create_upgrade_icon_image(icon_key, size=size)
        icons[icon_key] = ImageTk.PhotoImage(image)
    upgrade_icons = icons

def apply_upgrade_button_icon(button, icon_key):
    if button is None:
        return
    icon = upgrade_icons.get(icon_key)
    if icon is None:
        return
    try:
        button.config(image=icon, compound=tk.LEFT, anchor="w", padx=10)
        button.image = icon
    except Exception:
        pass


def _draw_paradox_icon_backdrop(draw, size, *, outer="#1e1b4b", inner="#312e81", outline="#7c3aed"):
    draw.rounded_rectangle((1, 1, size - 2, size - 2), radius=5, fill=outer, outline=outline, width=1)
    draw.rounded_rectangle((3, 3, size - 4, size - 4), radius=4, fill=inner, outline="#4c1d95", width=1)
    # Subtle stars to make the paradox set feel distinct.
    draw.ellipse((size * 0.20, size * 0.18, size * 0.25, size * 0.23), fill="#e9d5ff", outline=None)
    draw.ellipse((size * 0.74, size * 0.26, size * 0.79, size * 0.31), fill="#c4b5fd", outline=None)
    draw.ellipse((size * 0.68, size * 0.72, size * 0.73, size * 0.77), fill="#a5b4fc", outline=None)


def _create_paradox_building_icon_image(building_id, size=24):
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    _draw_paradox_icon_backdrop(draw, size=size)

    if building_id == "cursor":
        draw.polygon(((6, 4), (16, 10), (9, 20), (6, 16), (11, 10), (4, 7)), fill="#22d3ee", outline="#164e63")
        draw.arc((11, 3, 22, 14), start=210, end=30, fill="#f0abfc", width=2)
        draw.ellipse((14, 6, 17, 9), fill="#fef08a", outline="#b45309")
    elif building_id == "assistant":
        draw.ellipse((7, 3, 17, 11), fill="#e9d5ff", outline="#6d28d9", width=1)
        draw.polygon(((5, 12), (19, 12), (17, 22), (7, 22)), fill="#7c3aed", outline="#4c1d95", width=1)
        draw.line((9, 9, 11, 9), fill="#1f2937", width=1)
        draw.line((13, 9, 15, 9), fill="#1f2937", width=1)
        draw.line((11, 15, 8, 18), fill="#22d3ee", width=2)
    elif building_id == "oven":
        draw.rounded_rectangle((4, 5, 20, 22), radius=3, fill="#581c87", outline="#c084fc", width=1)
        draw.rounded_rectangle((7, 9, 17, 15), radius=2, fill="#111827", outline="#a855f7", width=1)
        draw.polygon(((9, 18), (12, 13), (15, 18), (13, 18), (15, 21), (10, 20), (11, 18)), fill="#fb7185", outline="#be123c")
    elif building_id == "bakery":
        draw.rectangle((4, 11, 20, 22), fill="#312e81", outline="#818cf8", width=1)
        draw.polygon(((3, 11), (12, 5), (21, 11)), fill="#4338ca", outline="#a5b4fc")
        draw.rectangle((10, 15, 14, 22), fill="#dbeafe", outline="#4338ca", width=1)
        draw.ellipse((6, 13, 9, 16), fill="#67e8f9", outline="#0e7490")
        draw.ellipse((15, 13, 18, 16), fill="#f0abfc", outline="#a21caf")
    elif building_id == "factory":
        draw.rectangle((4, 12, 20, 22), fill="#1f2937", outline="#6366f1", width=1)
        draw.rectangle((6, 7, 10, 15), fill="#334155", outline="#a5b4fc", width=1)
        draw.rectangle((13, 5, 17, 13), fill="#334155", outline="#a5b4fc", width=1)
        draw.ellipse((14, 2, 20, 8), fill="#22d3ee", outline="#0e7490", width=1)
        draw.line((6, 18, 18, 18), fill="#e9d5ff", width=1)
    elif building_id == "mine":
        draw.polygon(((4, 20), (12, 8), (20, 20)), fill="#0f172a", outline="#a78bfa", width=1)
        draw.line((7, 9, 17, 19), fill="#22d3ee", width=2)
        draw.line((16, 9, 8, 19), fill="#f0abfc", width=2)
        draw.ellipse((10, 14, 14, 18), fill="#fde047", outline="#a16207")
    elif building_id == "portal":
        draw.ellipse((3, 3, 21, 21), outline="#22d3ee", width=2)
        draw.ellipse((5, 5, 19, 19), outline="#a78bfa", width=2)
        draw.arc((7, 7, 17, 17), start=35, end=325, fill="#f0abfc", width=2)
        draw.polygon(((12, 3), (10, 7), (14, 7)), fill="#fef08a", outline="#a16207")
    elif building_id == "reactor":
        draw.rounded_rectangle((4, 5, 20, 22), radius=4, fill="#111827", outline="#818cf8", width=1)
        draw.rounded_rectangle((7, 8, 17, 18), radius=2, fill="#312e81", outline="#a855f7", width=1)
        draw.polygon(((12, 10), (10, 14), (12, 14), (11, 17), (14, 13), (12, 13)), fill="#fde047", outline="#b45309")
        draw.arc((2, 2, 22, 20), start=20, end=340, fill="#22d3ee", width=1)
    elif building_id == "time_lab":
        draw.rounded_rectangle((4, 5, 20, 22), radius=4, fill="#1e1b4b", outline="#a78bfa", width=1)
        draw.ellipse((7, 9, 17, 19), fill="#dbeafe", outline="#4338ca", width=1)
        draw.line((12, 14, 12, 10), fill="#1d4ed8", width=1)
        draw.line((12, 14, 15, 15), fill="#1d4ed8", width=1)
        draw.arc((2, 2, 22, 22), start=40, end=325, fill="#22d3ee", width=1)
        draw.polygon(((20, 9), (22, 11), (19, 12)), fill="#22d3ee", outline="#0e7490")
    else:
        draw.rounded_rectangle((4, 4, 20, 20), radius=4, fill="#312e81", outline="#a78bfa", width=1)
        draw.text((9, 6), "?", fill="#e0e7ff")

    return image


def _create_building_icon_image(building_id, size=24, dimension_id=DEFAULT_DIMENSION_ID):
    if str(dimension_id or DEFAULT_DIMENSION_ID).strip().lower() == CHRONO_RIFT_ID:
        return _create_paradox_building_icon_image(building_id, size=size)
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    if building_id == "cursor":
        draw.polygon(
            ((5, 3), (5, 20), (9, 16), (12, 22), (15, 20), (12, 14), (18, 14)),
            fill="#f8fafc",
            outline="#0f172a",
        )
        draw.ellipse((14, 2, 22, 10), outline="#f97316", width=2)
    elif building_id == "assistant":
        # Grandma icon
        draw.ellipse((7, 2, 17, 12), fill="#f7d6bf", outline="#8b5e3c", width=1)  # face
        draw.pieslice((5, 1, 19, 13), start=180, end=360, fill="#d1d5db", outline="#6b7280", width=1)  # hair
        draw.ellipse((11, 0, 15, 4), fill="#e5e7eb", outline="#6b7280", width=1)  # bun
        draw.ellipse((9, 6, 11, 8), outline="#374151", width=1)  # glasses L
        draw.ellipse((13, 6, 15, 8), outline="#374151", width=1)  # glasses R
        draw.line((11, 7, 13, 7), fill="#374151", width=1)
        draw.rounded_rectangle((5, 11, 19, 22), radius=4, fill="#c4b5fd", outline="#5b21b6", width=1)  # dress
        draw.rectangle((10, 14, 14, 22), fill="#7c3aed")
        draw.ellipse((3, 14, 7, 18), fill="#f7d6bf", outline="#8b5e3c", width=1)
        draw.line((3, 18, 1, 21), fill="#6b7280", width=2)  # cane
    elif building_id == "oven":
        draw.rounded_rectangle((3, 4, 21, 22), radius=3, fill="#d97706", outline="#78350f", width=2)
        draw.rounded_rectangle((6, 7, 18, 14), radius=2, fill="#fee2e2", outline="#7f1d1d", width=1)
        draw.arc((7, 13, 17, 21), start=200, end=340, fill="#fef3c7", width=2)
        draw.polygon(((12, 18), (9, 21), (12, 22), (15, 21)), fill="#fb7185", outline="#9f1239")
    elif building_id == "bakery":
        draw.rectangle((4, 10, 20, 22), fill="#fde68a", outline="#92400e", width=1)
        draw.polygon(((3, 10), (12, 4), (21, 10)), fill="#ef4444", outline="#991b1b")
        draw.rectangle((10, 14, 14, 22), fill="#f8fafc", outline="#64748b", width=1)
        draw.rectangle((6, 13, 9, 16), fill="#bfdbfe", outline="#1d4ed8", width=1)
        draw.rectangle((15, 13, 18, 16), fill="#bfdbfe", outline="#1d4ed8", width=1)
    elif building_id == "factory":
        draw.rectangle((4, 11, 20, 22), fill="#94a3b8", outline="#334155", width=1)
        draw.rectangle((6, 6, 10, 14), fill="#64748b", outline="#1e293b", width=1)
        draw.rectangle((13, 4, 17, 12), fill="#64748b", outline="#1e293b", width=1)
        draw.ellipse((14, 1, 20, 7), fill="#cbd5e1", outline="#94a3b8", width=1)
        draw.rectangle((7, 15, 9, 17), fill="#e2e8f0")
        draw.rectangle((11, 15, 13, 17), fill="#e2e8f0")
        draw.rectangle((15, 15, 17, 17), fill="#e2e8f0")
    elif building_id == "mine":
        draw.polygon(((4, 20), (12, 8), (20, 20)), fill="#78716c", outline="#44403c")
        draw.line((7, 8, 17, 18), fill="#f59e0b", width=3)
        draw.line((16, 8, 8, 18), fill="#f59e0b", width=3)
        draw.ellipse((9, 14, 15, 20), fill="#fde68a", outline="#a16207")
    elif building_id == "portal":
        draw.ellipse((3, 3, 21, 21), outline="#6366f1", width=3)
        draw.ellipse((6, 6, 18, 18), outline="#22d3ee", width=2)
        draw.arc((8, 8, 16, 16), start=20, end=300, fill="#a78bfa", width=2)
        draw.polygon(((12, 2), (10, 6), (14, 6)), fill="#facc15", outline="#a16207")
    elif building_id == "reactor":
        # Nuclear Cookie Reactor icon
        draw.rounded_rectangle((4, 5, 20, 22), radius=4, fill="#9ca3af", outline="#374151", width=1)  # reactor body
        draw.rounded_rectangle((7, 8, 17, 18), radius=2, fill="#111827", outline="#4b5563", width=1)  # core chamber
        draw.ellipse((8, 9, 16, 17), fill="#facc15", outline="#a16207", width=1)  # hot core
        draw.polygon(((12, 10), (10, 13), (12, 13), (11, 16), (14, 12), (12, 12)), fill="#fef08a", outline="#ca8a04")
        draw.ellipse((3, 2, 21, 20), outline="#22d3ee", width=1)  # radiation ring
        draw.polygon(((12, 9), (10, 13), (14, 13)), fill="#111827")
        draw.polygon(((9, 15), (13, 14), (11, 18)), fill="#111827")
        draw.polygon(((15, 15), (13, 14), (13, 18)), fill="#111827")
        draw.rectangle((6, 3, 8, 6), fill="#94a3b8", outline="#374151", width=1)  # pipe
        draw.rectangle((16, 3, 18, 6), fill="#94a3b8", outline="#374151", width=1)
    elif building_id == "time_lab":
        # Time Lab icon
        draw.rounded_rectangle((4, 5, 20, 22), radius=4, fill="#c4b5fd", outline="#5b21b6", width=1)
        draw.rounded_rectangle((7, 9, 17, 19), radius=2, fill="#eef2ff", outline="#4338ca", width=1)
        draw.ellipse((8, 10, 16, 18), fill="#dbeafe", outline="#1d4ed8", width=1)
        draw.line((12, 14, 12, 11), fill="#1d4ed8", width=1)
        draw.line((12, 14, 14, 15), fill="#1d4ed8", width=1)
        draw.arc((2, 1, 22, 21), start=30, end=330, fill="#22d3ee", width=1)
        draw.polygon(((20, 8), (22, 10), (19, 11)), fill="#22d3ee", outline="#0e7490")
        draw.rectangle((8, 3, 10, 6), fill="#a5b4fc", outline="#4338ca", width=1)
        draw.rectangle((14, 3, 16, 6), fill="#a5b4fc", outline="#4338ca", width=1)
    else:
        draw.rounded_rectangle((3, 3, 21, 21), radius=5, fill="#cbd5e1", outline="#64748b", width=1)
        draw.text((9, 6), "?", fill="#0f172a")

    return image


def build_building_icons(size=24):
    global building_icons, building_icons_by_dimension
    icons_default = {}
    icons_paradox = {}
    for building in economy_engine.config.buildings:
        b_id = building["id"]
        image_default = _create_building_icon_image(b_id, size=size, dimension_id=DEFAULT_DIMENSION_ID)
        image_paradox = _create_building_icon_image(b_id, size=size, dimension_id=CHRONO_RIFT_ID)
        icons_default[b_id] = ImageTk.PhotoImage(image_default)
        icons_paradox[b_id] = ImageTk.PhotoImage(image_paradox)
    building_icons_by_dimension = {
        DEFAULT_DIMENSION_ID: icons_default,
        CHRONO_RIFT_ID: icons_paradox,
    }
    # Backward compatible alias used by older helper code paths.
    building_icons = icons_default


def _active_building_icon_map():
    dim_id = _active_dimension_id()
    if isinstance(building_icons_by_dimension, dict):
        if dim_id in building_icons_by_dimension:
            return building_icons_by_dimension.get(dim_id) or {}
        if DEFAULT_DIMENSION_ID in building_icons_by_dimension:
            return building_icons_by_dimension.get(DEFAULT_DIMENSION_ID) or {}
    return building_icons if isinstance(building_icons, dict) else {}


def apply_building_button_icon(button, building_id):
    if button is None:
        return
    icon = _active_building_icon_map().get(building_id)
    if icon is None:
        return
    try:
        button.config(image=icon, compound=tk.LEFT, anchor="w", padx=10)
        button.image = icon
    except Exception:
        pass


def _create_status_ui_icon_image(icon_key, size=15):
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    cx = size / 2.0
    cy = size / 2.0

    if icon_key == "event_idle":
        draw.ellipse((2, 2, size - 3, size - 3), outline="#64748b", width=2)
        draw.line((cx, 4, cx, size - 4), fill="#64748b", width=2)
    elif icon_key == "event_active":
        draw.ellipse((1, 1, size - 2, size - 2), fill="#fef3c7", outline="#ca8a04", width=1)
        draw.polygon(
            _star_polygon(cx, cy, size * 0.30, size * 0.14, points=6),
            fill="#f59e0b",
            outline="#92400e",
        )
    elif icon_key == "sync_live":
        draw.ellipse((2, 2, size - 3, size - 3), fill="#dcfce7", outline="#16a34a", width=1)
        draw.line((4, cy, cx - 1, size - 4), fill="#15803d", width=2)
        draw.line((cx - 1, size - 4, size - 3, 4), fill="#15803d", width=2)
    elif icon_key == "sync_syncing":
        draw.ellipse((2, 2, size - 3, size - 3), outline="#1d4ed8", width=2)
        draw.arc((3, 3, size - 4, size - 4), start=20, end=250, fill="#60a5fa", width=2)
        draw.polygon(
            ((size - 5, 4), (size - 1, 4), (size - 3, 8)),
            fill="#1d4ed8",
            outline="#1d4ed8",
        )
    elif icon_key == "sync_error":
        draw.polygon(
            ((cx, 1), (size - 2, size - 2), (2, size - 2)),
            fill="#fee2e2",
            outline="#b91c1c",
        )
        draw.line((cx, 4, cx, size - 6), fill="#b91c1c", width=2)
        draw.ellipse((cx - 1, size - 4, cx + 1, size - 2), fill="#b91c1c")
    elif icon_key == "sync_stale":
        draw.ellipse((2, 2, size - 3, size - 3), fill="#fef3c7", outline="#a16207", width=1)
        draw.line((cx, cy, cx, 5), fill="#92400e", width=2)
        draw.line((cx, cy, size - 5, cy + 2), fill="#92400e", width=2)
    elif icon_key == "clock":
        draw.ellipse((2, 2, size - 3, size - 3), fill="#f8fafc", outline="#475569", width=1)
        draw.line((cx, cy, cx, 5), fill="#334155", width=2)
        draw.line((cx, cy, size - 5, cy + 1), fill="#334155", width=2)
    elif icon_key == "next":
        draw.rounded_rectangle((1, 2, size - 2, size - 3), radius=4, fill="#dbeafe", outline="#1d4ed8", width=1)
        draw.polygon(
            ((5, 4), (5, size - 5), (size - 4, cy)),
            fill="#2563eb",
            outline="#1e40af",
        )
    elif icon_key == "players":
        draw.ellipse((3, 2, 9, 8), fill="#86efac", outline="#15803d", width=1)
        draw.ellipse((8, 3, 13, 8), fill="#bbf7d0", outline="#15803d", width=1)
        draw.rounded_rectangle((2, 8, 10, size - 2), radius=3, fill="#dcfce7", outline="#15803d", width=1)
        draw.rounded_rectangle((7, 8, 14, size - 2), radius=3, fill="#ecfdf5", outline="#16a34a", width=1)
    elif icon_key == "rank":
        draw.ellipse((2, 1, size - 3, size - 4), fill="#dbeafe", outline="#2563eb", width=1)
        draw.polygon(_star_polygon(cx, cy - 1, size * 0.22, size * 0.10), fill="#2563eb", outline="#1e3a8a")
        draw.polygon(((5, size - 4), (7, size - 1), (9, size - 4)), fill="#60a5fa", outline="#1d4ed8")
        draw.polygon(((size - 9, size - 4), (size - 7, size - 1), (size - 5, size - 4)), fill="#60a5fa", outline="#1d4ed8")
    elif icon_key == "summary":
        draw.rounded_rectangle((2, 2, size - 3, size - 3), radius=3, fill="#f8fafc", outline="#64748b", width=1)
        draw.line((4, 5, size - 5, 5), fill="#475569", width=1)
        draw.line((4, 8, size - 6, 8), fill="#475569", width=1)
        draw.line((4, 11, size - 7, 11), fill="#475569", width=1)
    elif icon_key == "dimension_paradox":
        # Dedicated icon for Paradoxon Dimenzio: portal ring + temporal spark.
        draw.ellipse((1, 1, size - 2, size - 2), fill="#ede9fe", outline="#7c3aed", width=1)
        draw.ellipse((3, 3, size - 4, size - 4), fill="#312e81", outline="#a78bfa", width=1)
        draw.arc((4, 4, size - 5, size - 5), start=25, end=300, fill="#c4b5fd", width=2)
        draw.polygon(
            _star_polygon(cx + (size * 0.08), cy - (size * 0.07), size * 0.16, size * 0.08, points=6),
            fill="#f5d0fe",
            outline="#d946ef",
        )
        draw.ellipse(
            (cx - (size * 0.07), cy + (size * 0.10), cx + (size * 0.07), cy + (size * 0.24)),
            fill="#22d3ee",
            outline="#0891b2",
            width=1,
        )
    else:
        draw.rounded_rectangle((2, 2, size - 3, size - 3), radius=3, fill="#e2e8f0", outline="#64748b", width=1)
        draw.line((4, 4, size - 5, size - 5), fill="#64748b", width=1)

    return image


def build_status_ui_icons(size=15):
    global status_ui_icons
    icons = {}
    for icon_key in (
        "event_idle",
        "event_active",
        "sync_live",
        "sync_syncing",
        "sync_error",
        "sync_stale",
        "clock",
        "next",
        "players",
        "rank",
        "summary",
        "dimension_paradox",
    ):
        image = _create_status_ui_icon_image(icon_key, size=size)
        icons[icon_key] = ImageTk.PhotoImage(image)
    status_ui_icons = icons


def _set_status_icon_label(label, icon_key, *, bg=None):
    if label is None:
        return
    icon = status_ui_icons.get(str(icon_key), status_ui_icons.get("sync_stale"))
    if icon is None:
        return
    try:
        config_kwargs = {"image": icon}
        if bg is not None:
            config_kwargs["bg"] = bg
        label.config(**config_kwargs)
        label.image = icon
    except Exception:
        pass


def open_upgrades_shop():
    upgrades_window = tk.Toplevel(root)
    apply_standard_modal_shell(upgrades_window)
    upgrades_window.title("Upgrades")
    upgrades_window.config(bg=UI_SURFACE)
    try:
        upgrades_window.attributes("-alpha", 0.9)
    except Exception:
        pass

    title_label = tk.Label(
        upgrades_window,
        text="Upgrades",
        font=("Segoe UI", 12, "bold"),
        bg=UI_SURFACE,
        fg=UI_TEXT_PRIMARY,
    )
    title_label.pack(pady=10)

    cps_label = tk.Label(
        upgrades_window,
        text=f"Current CPS: {get_cps()}",
        font=("Segoe UI", 10),
        bg=UI_SURFACE,
        fg=UI_TEXT_MUTED,
    )
    cps_label.pack(pady=5)

    # Click multiplier upgrade
    click_base_cost = economy_engine.next_upgrade_cost("click_power", economy_state.click_upgrade_level)
    click_cost = apply_purchase_price_modifiers(click_base_cost)
    click_text = (
        f"Click Multiplier x{format_multiplier(click_multiplier)} -> "
        f"x{format_multiplier(click_multiplier * CLICK_UPGRADE_MULTIPLIER_STEP)} "
        f"({format_cookies(click_cost)} cookies)"
    )
    click_btn = tk.Button(
        upgrades_window,
        text=click_text,
        width=40,
        command=lambda: (buy_upgrade(), upgrades_window.destroy(), open_upgrades_shop())
    )
    style_economy_button(click_btn)
    apply_upgrade_button_icon(click_btn, "click")
    click_btn.pack(pady=5, padx=10, fill=tk.X)

    # Offline cookies-per-second upgrade
    if offline_level >= offline_max_level:
        offline_text = f"Offline CPS L{offline_level}/{offline_max_level} (Max)"
        offline_btn = tk.Button(
            upgrades_window,
            text=offline_text,
            width=40,
            state="disabled"
        )
    else:
        base_cost = offline_upgrade_cost(offline_level)
        cost = apply_purchase_price_modifiers(base_cost)
        lock_note = " (buy once to enable offline cookies)" if not offline_upgrade_purchased else ""
        offline_text = (
            f"Offline CPS L{offline_level}/{offline_max_level} (+1 CPS) - "
            f"{format_cookies(cost)} cookies{lock_note}"
        )
        offline_btn = tk.Button(
            upgrades_window,
            text=offline_text,
            width=40,
            command=lambda: (buy_offline_upgrade(), upgrades_window.destroy(), open_upgrades_shop())
        )
    style_economy_button(offline_btn)
    if offline_btn.cget("state") != "normal":
        offline_btn.config(bg=ECONOMY_BUTTON_DISABLED_BG, fg=UI_TEXT_MUTED)
    apply_upgrade_button_icon(offline_btn, "offline")
    offline_btn.pack(pady=5, padx=10, fill=tk.X)

    # Crit chance upgrade
    crit_chance_hard_capped = (not _crit_chance_level_has_effect(crit_chance_level))
    if crit_chance_level >= crit_chance_max_level or crit_chance_hard_capped:
        if crit_chance_hard_capped and crit_chance_level < crit_chance_max_level:
            hard_cap_pct = get_crit_chance_cap(max_level_hint=crit_chance_max_level) * 100.0
            crit_chance_text = (
                f"Crit Chance L{crit_chance_level}/{crit_chance_max_level} "
                f"(Hard Cap {hard_cap_pct:.1f}%)"
            )
        else:
            crit_chance_text = f"Crit Chance L{crit_chance_level}/{crit_chance_max_level} (Max)"
        crit_chance_btn = tk.Button(
            upgrades_window,
            text=crit_chance_text,
            width=40,
            state="disabled"
        )
    else:
        chance_base_cost = crit_chance_upgrade_cost(crit_chance_level)
        chance_cost = apply_purchase_price_modifiers(chance_base_cost)
        next_chance = min(
            get_crit_chance_cap(max_level_hint=crit_chance_max_level),
            CRIT_CLICK_CHANCE + ((crit_chance_level + 1) * CRIT_CHANCE_STEP),
        ) * 100.0
        crit_chance_text = (
            f"Crit Chance L{crit_chance_level}/{crit_chance_max_level} -> {next_chance:.1f}% "
            f"({format_cookies(chance_cost)} cookies)"
        )
        crit_chance_btn = tk.Button(
            upgrades_window,
            text=crit_chance_text,
            width=40,
            command=lambda: (buy_crit_chance_upgrade(), upgrades_window.destroy(), open_upgrades_shop())
        )
    style_economy_button(crit_chance_btn)
    if crit_chance_btn.cget("state") != "normal":
        crit_chance_btn.config(bg=ECONOMY_BUTTON_DISABLED_BG, fg=UI_TEXT_MUTED)
    apply_upgrade_button_icon(crit_chance_btn, "crit_chance")
    crit_chance_btn.pack(pady=5, padx=10, fill=tk.X)

    # Crit power upgrade
    if crit_power_level >= crit_power_max_level:
        crit_power_text = f"Crit Power L{crit_power_level}/{crit_power_max_level} (Max)"
        crit_power_btn = tk.Button(
            upgrades_window,
            text=crit_power_text,
            width=40,
            state="disabled"
        )
    else:
        power_base_cost = crit_power_upgrade_cost(crit_power_level)
        power_cost = apply_purchase_price_modifiers(power_base_cost)
        crit_power_text = (
            f"Crit Power x{get_crit_multiplier():.2f} -> x{get_crit_multiplier() + CRIT_POWER_STEP:.2f} "
            f"({format_cookies(power_cost)} cookies)"
        )
        crit_power_btn = tk.Button(
            upgrades_window,
            text=crit_power_text,
            width=40,
            command=lambda: (buy_crit_power_upgrade(), upgrades_window.destroy(), open_upgrades_shop())
        )
    style_economy_button(crit_power_btn)
    if crit_power_btn.cget("state") != "normal":
        crit_power_btn.config(bg=ECONOMY_BUTTON_DISABLED_BG, fg=UI_TEXT_MUTED)
    apply_upgrade_button_icon(crit_power_btn, "crit_power")
    crit_power_btn.pack(pady=5, padx=10, fill=tk.X)

    # XP boost upgrade
    if xp_boost_level >= xp_boost_max_level:
        xp_boost_text = f"XP Boost L{xp_boost_level}/{xp_boost_max_level} (Max)"
        xp_boost_btn = tk.Button(
            upgrades_window,
            text=xp_boost_text,
            width=40,
            state="disabled"
        )
    else:
        xp_base_cost = xp_boost_upgrade_cost(xp_boost_level)
        xp_cost = apply_purchase_price_modifiers(xp_base_cost)
        current_state = _clone_economy_state()
        next_state = _clone_economy_state()
        next_state.xp_boost_level += 1
        prestige_xp_mult = float(get_prestige_shop_multiplier("xp_boost_prestige"))
        current_xp_total = float(economy_engine.xp_gain_multiplier(current_state)) * prestige_xp_mult
        next_xp_total = float(economy_engine.xp_gain_multiplier(next_state)) * prestige_xp_mult
        xp_boost_text = (
            f"XP Boost x{current_xp_total:.2f} -> x{next_xp_total:.2f} "
            f"({format_cookies(xp_cost)} cookies)"
        )
        xp_boost_btn = tk.Button(
            upgrades_window,
            text=xp_boost_text,
            width=40,
            command=lambda: (buy_xp_boost_upgrade(), upgrades_window.destroy(), open_upgrades_shop())
        )
    style_economy_button(xp_boost_btn)
    if xp_boost_btn.cget("state") != "normal":
        xp_boost_btn.config(bg=ECONOMY_BUTTON_DISABLED_BG, fg=UI_TEXT_MUTED)
    apply_upgrade_button_icon(xp_boost_btn, "xp_boost")
    xp_boost_btn.pack(pady=5, padx=10, fill=tk.X)

    auto_fit_toplevel_to_content(upgrades_window, min_width=430, min_height=430)

def change_volume(value):
    global volume_percent
    try:
        volume_percent = max(0.0, min(100.0, float(value)))
    except Exception:
        volume_percent = 70.0
    volume = volume_percent / 100.0
    if AUDIO_AVAILABLE:
        try:
            pygame.mixer.music.set_volume(volume)
        except Exception:
            pass


def change_sfx_volume(value):
    global sfx_volume_percent
    try:
        sfx_volume_percent = max(0.0, min(100.0, float(value)))
    except Exception:
        sfx_volume_percent = 80.0
    apply_sfx_volume()

ACTION_BUTTON_TRANSITION_STEPS = 7
ACTION_BUTTON_TRANSITION_DELAY_MS = 14


def _animate_action_button_style(button, target_bg, target_border, target_fg):
    if button is None or not button.winfo_exists():
        return
    start_bg = str(button.cget("bg"))
    start_border = str(button.cget("highlightbackground"))
    start_fg = str(button.cget("fg"))
    if not start_bg.startswith("#"):
        start_bg = target_bg
    if not start_border.startswith("#"):
        start_border = target_border
    if not start_fg.startswith("#"):
        start_fg = target_fg

    job = getattr(button, "_action_btn_anim_job", None)
    if job is not None:
        try:
            button.after_cancel(job)
        except Exception:
            pass
        button._action_btn_anim_job = None

    def step(index=1):
        if button is None or not button.winfo_exists():
            return
        mix = index / float(max(1, ACTION_BUTTON_TRANSITION_STEPS))
        try:
            button.config(
                bg=_blend_color(start_bg, target_bg, mix),
                fg=_blend_color(start_fg, target_fg, mix),
                highlightbackground=_blend_color(start_border, target_border, mix),
                activebackground=target_bg,
                activeforeground=target_fg,
            )
        except Exception:
            button._action_btn_anim_job = None
            return
        if index < ACTION_BUTTON_TRANSITION_STEPS:
            button._action_btn_anim_job = button.after(
                ACTION_BUTTON_TRANSITION_DELAY_MS,
                step,
                index + 1,
            )
        else:
            button._action_btn_anim_job = None

    step()


def style_action_button(button, normal_bg, hover_bg):
    """Apply polished action-button styling with smooth hover transitions."""
    normal_border = _blend_color(normal_bg, UI_BORDER, 0.42)
    hover_border = _blend_color(hover_bg, UI_ACCENT, 0.22)
    hover_fg = _blend_color(UI_TEXT_PRIMARY, "#1d4ed8", 0.18)
    button.config(
        bg=normal_bg,
        fg=UI_TEXT_PRIMARY,
        activebackground=hover_bg,
        activeforeground=hover_fg,
        relief=tk.FLAT,
        borderwidth=1,
        highlightthickness=1,
        highlightbackground=normal_border,
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        padx=9,
        pady=4
    )
    if not getattr(button, "_action_btn_hover_bound", False):
        button.bind(
            "<Enter>",
            lambda _event, b=button, bg=hover_bg, bd=hover_border, fg=hover_fg: _animate_action_button_style(b, bg, bd, fg),
            add="+",
        )
        button.bind(
            "<Leave>",
            lambda _event, b=button, bg=normal_bg, bd=normal_border, fg=UI_TEXT_PRIMARY: _animate_action_button_style(b, bg, bd, fg),
            add="+",
        )
        button._action_btn_hover_bound = True


def _cancel_widget_job(widget, attr_name):
    if widget is None:
        return
    job = getattr(widget, attr_name, None)
    if job is None:
        return
    try:
        widget.after_cancel(job)
    except Exception:
        pass
    setattr(widget, attr_name, None)


def animate_economy_button_bg(button, hover=False):
    if button is None or not button.winfo_exists():
        return
    if str(button.cget("state")) != "normal":
        return

    target_bg = ECONOMY_BUTTON_HOVER_BG if hover else ECONOMY_BUTTON_BG
    target_border = "#86efac" if hover else "#bbf7d0"
    start_bg = str(button.cget("bg"))
    start_border = str(button.cget("highlightbackground"))
    if not start_bg.startswith("#"):
        start_bg = ECONOMY_BUTTON_BG
    if not start_border.startswith("#"):
        start_border = "#bbf7d0"

    _cancel_widget_job(button, "_economy_button_anim_job")

    def step(index=1):
        if button is None or not button.winfo_exists():
            return
        if str(button.cget("state")) != "normal":
            button._economy_button_anim_job = None
            return
        mix = index / float(max(1, ECONOMY_TRANSITION_STEPS))
        bg_color = _blend_color(start_bg, target_bg, mix)
        border_color = _blend_color(start_border, target_border, mix)
        try:
            button.config(bg=bg_color, activebackground=target_bg, highlightbackground=border_color)
        except Exception:
            button._economy_button_anim_job = None
            return
        if index < ECONOMY_TRANSITION_STEPS:
            button._economy_button_anim_job = button.after(
                ECONOMY_TRANSITION_DELAY_MS,
                step,
                index + 1,
            )
        else:
            button._economy_button_anim_job = None

    step()


def animate_economy_button_palette(button, target_bg, target_fg, target_border):
    if button is None or not button.winfo_exists():
        return

    start_bg = str(button.cget("bg"))
    start_fg = str(button.cget("fg"))
    start_border = str(button.cget("highlightbackground"))
    if not start_bg.startswith("#"):
        start_bg = target_bg
    if not start_fg.startswith("#"):
        start_fg = target_fg
    if not start_border.startswith("#"):
        start_border = target_border

    _cancel_widget_job(button, "_economy_button_palette_job")

    def step(index=1):
        if button is None or not button.winfo_exists():
            return
        mix = index / float(max(1, ECONOMY_TRANSITION_STEPS))
        bg_color = _blend_color(start_bg, target_bg, mix)
        fg_color = _blend_color(start_fg, target_fg, mix)
        border_color = _blend_color(start_border, target_border, mix)
        try:
            button.config(bg=bg_color, fg=fg_color, highlightbackground=border_color)
        except Exception:
            button._economy_button_palette_job = None
            return
        if index < ECONOMY_TRANSITION_STEPS:
            button._economy_button_palette_job = button.after(
                ECONOMY_TRANSITION_DELAY_MS,
                step,
                index + 1,
            )
        else:
            button._economy_button_palette_job = None

    step()


def animate_newly_affordable_button(button):
    if button is None or not button.winfo_exists():
        return
    _cancel_widget_job(button, "_economy_affordable_pulse_job")
    pulse_bg = ["#ecfccb", "#d9f99d", "#bef264", "#d9f99d", "#ecfccb"]
    pulse_border = ["#a3e635", "#84cc16", "#65a30d", "#84cc16", "#a3e635"]

    def step(index=0):
        if button is None or not button.winfo_exists():
            return
        try:
            bg = pulse_bg[index]
            border = pulse_border[index]
            button.config(
                bg=bg,
                highlightbackground=border,
                activebackground=_blend_color(bg, "#bbf7d0", 0.4),
            )
        except Exception:
            button._economy_affordable_pulse_job = None
            return
        if index + 1 < len(pulse_bg):
            button._economy_affordable_pulse_job = button.after(74, step, index + 1)
        else:
            button._economy_affordable_pulse_job = None

    step()


def set_economy_button_state(button, enabled, text=None, keep_clickable=False):
    if button is None or not button.winfo_exists():
        return
    previous_enabled = getattr(button, "_economy_prev_enabled", None)
    first_observation = previous_enabled is None
    newly_affordable = (previous_enabled is False) and bool(enabled)
    button._economy_prev_enabled = bool(enabled)
    button._economy_is_affordable = bool(enabled)

    current_text = str(button.cget("text"))
    target_text = current_text if text is None else str(text)
    if text is not None:
        try:
            button.config(text=text)
        except Exception:
            pass

    target_bg = ECONOMY_BUTTON_BG if enabled else ECONOMY_BUTTON_DISABLED_BG
    target_fg = "#14532d" if enabled else UI_TEXT_MUTED
    target_border = "#bbf7d0" if enabled else "#cbd5e1"
    target_active_bg = ECONOMY_BUTTON_HOVER_BG if enabled else ECONOMY_BUTTON_DISABLED_BG
    target_active_fg = "#14532d" if enabled else UI_TEXT_MUTED
    target_state = "normal" if (enabled or keep_clickable) else "disabled"
    target_key = (
        target_text,
        target_state,
        bool(keep_clickable),
        target_bg,
        target_fg,
        target_border,
        target_active_bg,
        target_active_fg,
    )

    if getattr(button, "_economy_state_key", None) == target_key:
        return

    desired_cursor = "hand2" if target_state == "normal" else "arrow"
    try:
        config_kwargs = {
            "activebackground": target_active_bg,
            "activeforeground": target_active_fg,
            "disabledforeground": UI_TEXT_MUTED,
        }
        if str(button.cget("cursor")) != desired_cursor:
            config_kwargs["cursor"] = desired_cursor
        button.config(**config_kwargs)
    except Exception:
        pass

    current_state = str(button.cget("state"))
    if current_state != target_state:
        try:
            button.config(state=target_state)
        except Exception:
            pass

    animate_economy_button_palette(button, target_bg, target_fg, target_border)
    button._economy_state_key = target_key
    if not first_observation and newly_affordable:
        animate_newly_affordable_button(button)


def animate_economy_row_bg(row, hover=False):
    if row is None or not row.winfo_exists():
        return

    target_bg = ECONOMY_CARD_HOVER_BG if hover else ECONOMY_CARD_BG
    target_border = ECONOMY_CARD_HOVER_BORDER if hover else UI_BORDER
    start_bg = str(row.cget("bg"))
    start_border = str(row.cget("highlightbackground"))
    if not start_bg.startswith("#"):
        start_bg = ECONOMY_CARD_BG
    if not start_border.startswith("#"):
        start_border = UI_BORDER

    labels = [child for child in row.winfo_children() if isinstance(child, tk.Label)]
    _cancel_widget_job(row, "_economy_row_anim_job")

    def step(index=1):
        if row is None or not row.winfo_exists():
            return
        mix = index / float(max(1, ECONOMY_TRANSITION_STEPS))
        bg_color = _blend_color(start_bg, target_bg, mix)
        border_color = _blend_color(start_border, target_border, mix)
        try:
            row.config(bg=bg_color, highlightbackground=border_color)
            for info_label in labels:
                if info_label.winfo_exists():
                    info_label.config(bg=bg_color)
        except Exception:
            row._economy_row_anim_job = None
            return
        if index < ECONOMY_TRANSITION_STEPS:
            row._economy_row_anim_job = row.after(
                ECONOMY_TRANSITION_DELAY_MS,
                step,
                index + 1,
            )
        else:
            row._economy_row_anim_job = None

    step()


def bind_economy_row_hover(row):
    if row is None or not row.winfo_exists():
        return
    if getattr(row, "_economy_row_hover_bound", False):
        return
    row._economy_row_hover_bound = True

    def on_enter(_event):
        animate_economy_row_bg(row, hover=True)

    def on_leave(_event):
        def settle():
            if row is None or not row.winfo_exists():
                return
            try:
                pointer_x = row.winfo_pointerx()
                pointer_y = row.winfo_pointery()
                inside = (
                    row.winfo_rootx() <= pointer_x <= (row.winfo_rootx() + row.winfo_width())
                    and row.winfo_rooty() <= pointer_y <= (row.winfo_rooty() + row.winfo_height())
                )
            except Exception:
                inside = False
            if not inside:
                animate_economy_row_bg(row, hover=False)

        row.after(10, settle)

    for widget in [row, *row.winfo_children()]:
        try:
            widget.bind("<Enter>", on_enter, add="+")
            widget.bind("<Leave>", on_leave, add="+")
        except Exception:
            pass


def style_economy_button(button):
    if button is None:
        return
    _cancel_widget_job(button, "_economy_button_anim_job")
    _cancel_widget_job(button, "_economy_button_palette_job")
    button._economy_state_key = None
    button.config(
        bg=ECONOMY_BUTTON_BG,
        fg="#14532d",
        activebackground=ECONOMY_BUTTON_HOVER_BG,
        activeforeground="#14532d",
        relief=tk.FLAT,
        borderwidth=1,
        highlightthickness=1,
        highlightbackground="#bbf7d0",
        cursor="hand2",
        font=("Segoe UI", 9, "bold"),
        padx=10,
        pady=5,
        disabledforeground=UI_TEXT_MUTED,
    )
    if not getattr(button, "_economy_button_hover_bound", False):
        button.bind("<Enter>", lambda _event, b=button: animate_economy_button_bg(b, hover=True), add="+")
        button.bind("<Leave>", lambda _event, b=button: animate_economy_button_bg(b, hover=False), add="+")
        button._economy_button_hover_bound = True


def apply_quick_actions_transparency():
    """Best-effort transparent backgrounds for quick-action containers on supported Tk builds."""
    for widget_name in (
        "middle_click_area",
        "bottom_controls_dock",
        "bottom_controls_row",
        "quick_actions_card",
        "actions_label",
        "actions_row_1",
        "actions_row_2",
        "merchant_amount_label",
        "merchant_amount_hint_label",
        "merchant_odds_label",
        "merchant_quickbet_frame",
        "prestige_frame",
        "prestige_status_label",
    ):
        widget = globals().get(widget_name)
        if widget is None:
            continue
        try:
            widget.config(bg="systemTransparent")
        except Exception:
            pass


def auto_fit_toplevel_to_content(window, min_width=360, min_height=260):
    """Resize a Toplevel to fit packed content so newly added buttons remain visible."""
    if window is None or not window.winfo_exists():
        return
    try:
        window.update_idletasks()
    except Exception:
        return

    req_width = window.winfo_reqwidth() + 12
    req_height = window.winfo_reqheight() + 12
    screen_width = window.winfo_screenwidth()
    screen_height = window.winfo_screenheight()

    target_width = int(max(min_width, min(req_width, screen_width - 40)))
    target_height = int(max(min_height, min(req_height, screen_height - 90)))
    pos_x = max(0, (screen_width - target_width) // 2)
    pos_y = max(10, (screen_height - target_height) // 5)

    window.geometry(f"{target_width}x{target_height}+{pos_x}+{pos_y}")

def on_space_click(event=None):
    global space_click_lock
    focused_widget = root.focus_get()
    if isinstance(focused_widget, (tk.Entry, tk.Text)):
        return None
    if space_click_lock:
        return "break"
    space_click_lock = True
    increment_clicks()
    return "break"


def on_space_release(event=None):
    global space_click_lock
    space_click_lock = False
    return None


def on_quick_save(event=None):
    save_game()
    notify("Game saved.")
    return "break"

def on_open_backpack(event=None):
    open_achievements()
    return "break"

def on_open_achievements(event=None):
    open_achievements()
    return "break"


def on_cookie_right_click(event=None):
    if "wrong_button" not in unlocked_achievements and "wrong_button" in ACHIEVEMENTS:
        unlock_achievement("wrong_button")
    return "break"


def is_hidden_achievement(achievement_id, achievement=None):
    data = achievement if isinstance(achievement, dict) else ACHIEVEMENTS.get(achievement_id, {})
    return bool(data.get("hidden", False))


def get_tracked_achievement_counts(unlocked_ids=None):
    source = unlocked_achievements if unlocked_ids is None else unlocked_ids
    if not isinstance(source, (set, list, tuple)):
        source = []
    unlocked_set = {str(item).strip() for item in source}
    tracked_total = 0
    tracked_unlocked = 0
    for achievement_id, achievement in ACHIEVEMENTS.items():
        if is_hidden_achievement(achievement_id, achievement):
            continue
        tracked_total += 1
        if achievement_id in unlocked_set:
            tracked_unlocked += 1
    tracked_total = max(0, int(tracked_total))
    tracked_unlocked = max(0, int(tracked_unlocked))
    return {
        "unlocked": tracked_unlocked,
        "total": tracked_total,
        "complete": bool(tracked_total > 0 and tracked_unlocked >= tracked_total),
    }


def clear_active_vfx():
    """Remove currently rendered VFX items from the canvas."""
    global effects_particles, floating_text_effects, cookie_squish_items, cookie_squish_job
    global floating_text_layout_state, event_signature_items, festival_confetti_spawn_budget, event_signature_phase
    global pending_floating_cookie_gain, pending_floating_cookie_crit, pending_floating_origin
    global pending_floating_side_hint, pending_floating_text_flush_job
    if effects_canvas is not None and effects_canvas.winfo_exists():
        for particle in effects_particles:
            _delete_canvas_item(particle.get("id"))
        for floating in floating_text_effects:
            _delete_canvas_item(floating.get("glow_id"))
            _delete_canvas_item(floating.get("id"))
            _delete_canvas_item(floating.get("shadow_id"))
            _delete_canvas_item(floating.get("badge_id"))
            _delete_canvas_item(floating.get("badge_shadow_id"))
        for item_id in cookie_squish_items:
            _delete_canvas_item(item_id)
        for item_ids in list(event_signature_items.values()):
            for item_id in item_ids:
                _delete_canvas_item(item_id)
    effects_particles = deque()
    floating_text_effects = deque()
    floating_text_layout_state = {}
    cookie_squish_items = []
    event_signature_items = {}
    festival_confetti_spawn_budget = 0.0
    event_signature_phase = 0.0
    try:
        if cookie_squish_job is not None:
            root.after_cancel(cookie_squish_job)
    except Exception:
        pass
    try:
        if pending_floating_text_flush_job is not None:
            root.after_cancel(pending_floating_text_flush_job)
    except Exception:
        pass
    cookie_squish_job = None
    pending_floating_text_flush_job = None
    pending_floating_cookie_gain = 0
    pending_floating_cookie_crit = False
    pending_floating_origin = None
    pending_floating_side_hint = 1
    hide_effects_canvas_if_idle()


def _quest_metric_value(metric_id):
    metric_key = str(metric_id or "").strip()
    if metric_key == "level":
        return max(0, int(level))
    if metric_key == "lifetime_cookies":
        return max(0, int(economy_state.lifetime_cookies))
    if metric_key == "total_buildings":
        return sum(max(0, int(v)) for v in economy_state.buildings.values())
    if metric_key == "total_cps":
        return max(0, int(round(float(get_cps()) + float(get_hand_cps()))))
    if metric_key == "prestige_resets":
        return max(0, int(economy_state.prestige_resets))
    return 0


def _quest_metric_label(metric_id):
    metric_key = str(metric_id or "").strip()
    if metric_key == "level":
        return "level"
    if metric_key == "lifetime_cookies":
        return "lifetime cookies"
    if metric_key == "total_buildings":
        return "buildings"
    if metric_key == "total_cps":
        return "CPS"
    if metric_key == "prestige_resets":
        return "prestige resets"
    return "progress"


def _format_progress_value(metric_id, value):
    metric_key = str(metric_id or "").strip()
    numeric = max(0, int(value))
    if metric_key in {"lifetime_cookies", "total_cps"}:
        return format_cookies(numeric)
    return str(numeric)


def _normalize_loaded_active_quests(raw_value):
    normalized = {}
    if not isinstance(raw_value, dict):
        return normalized
    for quest_id, entry in raw_value.items():
        key = str(quest_id).strip()
        if key not in QUESTS or not isinstance(entry, dict):
            continue
        try:
            target = max(1, int(entry.get("target", 0)))
        except Exception:
            target = 0
        try:
            xp_reward = max(1, int(entry.get("xp_reward", 0)))
        except Exception:
            xp_reward = 0
        if target <= 0 or xp_reward <= 0:
            continue
        normalized[key] = {
            "target": int(target),
            "xp_reward": int(xp_reward),
        }
    return normalized


def _normalize_loaded_quest_completion_counts(raw_value):
    normalized = {}
    if not isinstance(raw_value, dict):
        return normalized
    for quest_id, count in raw_value.items():
        key = str(quest_id).strip()
        if key not in QUESTS:
            continue
        try:
            normalized[key] = max(0, int(count))
        except Exception:
            normalized[key] = 0
    return normalized


def _dynamic_quest_min_step(metric, baseline, completion_count):
    baseline_value = max(1, int(baseline))
    tier = max(0, int(completion_count))
    if metric == "level":
        return max(1, int(math.ceil(2 + (tier * 0.15))))
    if metric == "lifetime_cookies":
        return max(10_000, int(baseline_value * (0.22 + min(0.2, tier * 0.008))))
    if metric == "total_buildings":
        return max(3, int(math.ceil(3 + (tier * 0.2))))
    if metric == "total_cps":
        return max(100, int(baseline_value * (0.18 + min(0.22, tier * 0.01))))
    if metric == "prestige_resets":
        return max(1, int(math.ceil(1 + (tier * 0.12))))
    return max(1, int(math.ceil(baseline_value * 0.2)))


def _dynamic_quest_target(metric, current_value, base_target, completion_count):
    current = max(0, int(current_value))
    base = max(1, int(base_target))
    tier = max(0, int(completion_count))
    baseline = max(base, current)

    if metric == "level":
        growth = 1.18 + min(0.28, tier * 0.01)
        target = int(math.ceil(baseline * growth))
    elif metric == "lifetime_cookies":
        growth = 1.52 + min(0.48, tier * 0.015)
        target = int(math.ceil(baseline * growth))
    elif metric == "total_buildings":
        growth = 1.24 + min(0.22, tier * 0.008)
        target = int(math.ceil(baseline * growth))
    elif metric == "total_cps":
        growth = 1.40 + min(0.40, tier * 0.012)
        target = int(math.ceil(baseline * growth))
    elif metric == "prestige_resets":
        growth = 1.0
        target = int(math.ceil(baseline * growth))
    else:
        growth = 1.25
        target = int(math.ceil(baseline * growth))

    min_step = _dynamic_quest_min_step(metric, baseline, tier)
    return max(base, target, current + min_step)


def _dynamic_quest_xp_reward(metric, target_value, base_reward, completion_count):
    target = max(1, int(target_value))
    base = max(1, int(base_reward))
    tier = max(0, int(completion_count))

    log_scale = 1.0 + (min(12.0, math.log10(max(10, target))) * 0.78)
    tier_scale = 1.0 + min(3.5, tier * 0.08)
    metric_scale = 1.0
    if metric == "prestige_resets":
        metric_scale = 1.38
    elif metric == "total_cps":
        metric_scale = 1.24
    elif metric == "lifetime_cookies":
        metric_scale = 1.20

    target_bonus = int(round((float(target) ** QUEST_REWARD_TARGET_BONUS_EXP) * 42.0))
    reward_core = (base * log_scale * tier_scale * metric_scale) + QUEST_REWARD_BASE_FLAT_XP + target_bonus
    reward = int(round(reward_core * QUEST_REWARD_BUFF_MULTIPLIER))
    reward_floor = max(base * 5, 320)
    return max(reward_floor, min(QUEST_REWARD_MAX_XP, reward))


def _assign_dynamic_quest(quest_id, cfg, current_value=None):
    metric = str(cfg.get("metric", "")).strip()
    base_target = max(1, int(cfg.get("target", 1)))
    base_reward = max(1, int(cfg.get("xp_reward", 1)))
    current = max(0, int(_quest_metric_value(metric) if current_value is None else current_value))
    completion_count = max(0, int(quest_completion_counts.get(quest_id, 0)))
    target = _dynamic_quest_target(metric, current, base_target, completion_count)
    xp_reward = _dynamic_quest_xp_reward(metric, target, base_reward, completion_count)
    assigned = {
        "target": int(target),
        "xp_reward": int(xp_reward),
    }
    active_quests[quest_id] = assigned
    return assigned


def ensure_dynamic_quest_state():
    for quest_id in list(active_quests.keys()):
        if quest_id not in QUESTS:
            active_quests.pop(quest_id, None)
    for quest_id in list(quest_completion_counts.keys()):
        if quest_id not in QUESTS:
            quest_completion_counts.pop(quest_id, None)

    for quest_id, cfg in QUESTS.items():
        try:
            quest_completion_counts[quest_id] = max(0, int(quest_completion_counts.get(quest_id, 0)))
        except Exception:
            quest_completion_counts[quest_id] = 0
        current_assignment = active_quests.get(quest_id)
        if not isinstance(current_assignment, dict):
            _assign_dynamic_quest(quest_id, cfg)
            continue
        try:
            target = max(1, int(current_assignment.get("target", 0)))
            xp_reward = max(1, int(current_assignment.get("xp_reward", 0)))
        except Exception:
            target = 0
            xp_reward = 0
        if target <= 0 or xp_reward <= 0:
            _assign_dynamic_quest(quest_id, cfg)
            continue
        active_quests[quest_id] = {
            "target": int(target),
            "xp_reward": int(xp_reward),
        }


def _serialize_active_quests():
    ensure_dynamic_quest_state()
    serialized = {}
    for quest_id, cfg in active_quests.items():
        if quest_id not in QUESTS or not isinstance(cfg, dict):
            continue
        try:
            target = max(1, int(cfg.get("target", 1)))
        except Exception:
            target = 1
        try:
            xp_reward = max(1, int(cfg.get("xp_reward", 1)))
        except Exception:
            xp_reward = 1
        serialized[quest_id] = {
            "target": int(target),
            "xp_reward": int(xp_reward),
        }
    return serialized


def _serialize_quest_completion_counts():
    ensure_dynamic_quest_state()
    return {
        quest_id: max(0, int(quest_completion_counts.get(quest_id, 0)))
        for quest_id in QUESTS
    }


def get_quest_status_rows():
    ensure_dynamic_quest_state()
    rows = []
    for quest_id, cfg in QUESTS.items():
        metric = str(cfg.get("metric", "")).strip()
        assignment = active_quests.get(quest_id, {})
        target = max(1, int(assignment.get("target", cfg.get("target", 1))))
        current = max(0, int(_quest_metric_value(metric)))
        done = current >= target
        tier = max(0, int(quest_completion_counts.get(quest_id, 0))) + 1
        rows.append(
            {
                "id": quest_id,
                "name": str(cfg.get("name", quest_id)),
                "description": str(cfg.get("description", "")),
                "icon": str(cfg.get("icon", "📜")),
                "metric": metric,
                "current": int(current),
                "target": int(target),
                "xp_reward": max(1, int(assignment.get("xp_reward", cfg.get("xp_reward", 1)))),
                "tier": int(tier),
                "done": bool(done),
            }
        )
    return rows


def get_prestige_milestone_rows():
    rows = []
    resets = max(0, int(economy_state.prestige_resets))
    for cfg in PRESTIGE_MILESTONES:
        milestone_id = str(cfg.get("id", "")).strip()
        target = max(1, int(cfg.get("target_resets", 1)))
        done = bool(milestone_id in claimed_prestige_milestones) or resets >= target
        rows.append(
            {
                "id": milestone_id,
                "name": str(cfg.get("name", "Milestone")),
                "target_resets": int(target),
                "xp_reward": max(0, int(cfg.get("xp_reward", 0))),
                "prestige_points_reward": max(0, int(cfg.get("prestige_points_reward", 0))),
                "current_resets": int(resets),
                "done": bool(done),
            }
        )
    return rows


def get_next_quest_summary():
    rows = get_quest_status_rows()
    pending = [row for row in rows if not bool(row.get("done", False))]
    if not pending:
        return "Refreshing next dynamic quest targets..."
    pending.sort(key=lambda row: (int(row.get("target", 0)) - int(row.get("current", 0)), row.get("name", "")))
    row = pending[0]
    remaining = max(0, int(row.get("target", 0)) - int(row.get("current", 0)))
    return (
        f"{row.get('name', 'Quest')} (Tier {int(row.get('tier', 1))}): "
        f"{_format_progress_value(row.get('metric', ''), row.get('current', 0))}/"
        f"{_format_progress_value(row.get('metric', ''), row.get('target', 0))} "
        f"({_format_progress_value(row.get('metric', ''), remaining)} left)"
    )


def get_next_prestige_milestone_summary():
    rows = get_prestige_milestone_rows()
    pending = [row for row in rows if not bool(row.get("done", False))]
    if not pending:
        return "All prestige milestones claimed."
    pending.sort(key=lambda row: int(row.get("target_resets", 0)))
    row = pending[0]
    remaining = max(0, int(row.get("target_resets", 0)) - int(row.get("current_resets", 0)))
    return (
        f"{row.get('name', 'Milestone')}: "
        f"{format_cookies(int(row.get('current_resets', 0)))}/"
        f"{format_cookies(int(row.get('target_resets', 0)))} resets "
        f"({format_cookies(remaining)} left)"
    )


def check_and_reward_quests():
    ensure_dynamic_quest_state()
    total_xp_reward = 0
    completed_now = []
    for row in get_quest_status_rows():
        quest_id = str(row.get("id", "")).strip()
        if not quest_id or not bool(row.get("done", False)):
            continue
        reward = max(1, int(row.get("xp_reward", 1)))
        completion_tier = max(0, int(quest_completion_counts.get(quest_id, 0))) + 1
        total_xp_reward += reward
        completed_quests.add(quest_id)
        quest_completion_counts[quest_id] = completion_tier
        cfg = QUESTS.get(quest_id)
        if isinstance(cfg, dict):
            _assign_dynamic_quest(quest_id, cfg, current_value=row.get("current", 0))
        completed_now.append(
            {
                "name": row.get("name", "Quest"),
                "xp_reward": reward,
                "tier": completion_tier,
            }
        )

    if not completed_now:
        return False

    if total_xp_reward > 0:
        gain_xp(total_xp_reward)
    for row in completed_now:
        notify(
            f"📜 Quest complete: {row.get('name', 'Quest')} "
            f"(Tier {format_cookies(int(row.get('tier', 1)))} | +{format_cookies(int(row.get('xp_reward', 0)))} XP)"
        )
    save_game()
    return True


def check_and_reward_prestige_milestones():
    total_xp_reward = 0
    total_prestige_bonus = 0
    claimed_now = []
    for row in get_prestige_milestone_rows():
        milestone_id = str(row.get("id", "")).strip()
        if not milestone_id or milestone_id in claimed_prestige_milestones:
            continue
        if not bool(row.get("done", False)):
            continue
        claimed_prestige_milestones.add(milestone_id)
        total_xp_reward += max(0, int(row.get("xp_reward", 0)))
        total_prestige_bonus += max(0, int(row.get("prestige_points_reward", 0)))
        claimed_now.append(row)

    if not claimed_now:
        return False

    if total_prestige_bonus > 0:
        economy_state.prestige_points = int(max(0, int(economy_state.prestige_points)) + total_prestige_bonus)
        sync_legacy_economy_fields()
    if total_xp_reward > 0:
        gain_xp(total_xp_reward)
    for row in claimed_now:
        notify(
            f"🌀 Milestone reached: {row.get('name', 'Prestige milestone')} "
            f"(+{format_cookies(int(row.get('xp_reward', 0)))} XP, "
            f"+{format_pp(int(row.get('prestige_points_reward', 0)))})"
        )
    update_display(force_panel_refresh=True)
    save_game()
    return True


def get_total_buildings_owned():
    return sum(max(0, int(v)) for v in economy_state.buildings.values())


def get_next_builder_achievement_progress():
    total_buildings = int(get_total_buildings_owned())
    for target, achievement_id in BUILDER_ACHIEVEMENT_MILESTONES:
        target_value = max(0, int(target))
        if total_buildings < target_value:
            achievement = ACHIEVEMENTS.get(achievement_id, {})
            return {
                "current": total_buildings,
                "target": target_value,
                "remaining": max(0, target_value - total_buildings),
                "achievement_id": achievement_id,
                "achievement_name": str(achievement.get("name", achievement_id)),
                "complete": False,
            }
    return {
        "current": total_buildings,
        "target": int(BUILDER_ACHIEVEMENT_MILESTONES[-1][0]),
        "remaining": 0,
        "achievement_id": str(BUILDER_ACHIEVEMENT_MILESTONES[-1][1]),
        "achievement_name": str(ACHIEVEMENTS.get(BUILDER_ACHIEVEMENT_MILESTONES[-1][1], {}).get("name", "Builder IV")),
        "complete": True,
    }


def check_achievements():
    """Check and unlock achievements based on game state"""
    global clicks

    def unlock_if(achievement_id, condition):
        if condition and achievement_id not in unlocked_achievements and achievement_id in ACHIEVEMENTS:
            unlock_achievement(achievement_id)

    cookie_milestones = [
        (1, "first_click"),
        (100, "hundred_clicks"),
        (1000, "thousand_clicks"),
        (10000, "ten_thousand_clicks"),
        (100000, "hundred_thousand_clicks"),
        (1_000_000, "million_clicks"),
        (10_000_000, "ten_million_clicks"),
        (1_000_000_000, "billion_clicks"),
    ]
    for threshold, achievement_id in cookie_milestones:
        unlock_if(achievement_id, clicks >= threshold)

    # Upgrade milestone(s)
    has_any_upgrade = (
        economy_state.click_upgrade_level > 0
        or economy_state.crit_chance_level > 0
        or economy_state.crit_power_level > 0
        or economy_state.xp_boost_level > 0
        or any(v > 0 for v in economy_state.buildings.values())
    )
    unlock_if("first_upgrade", has_any_upgrade)

    total_upgrade_levels = (
        int(economy_state.click_upgrade_level)
        + int(economy_state.crit_chance_level)
        + int(economy_state.crit_power_level)
        + int(economy_state.xp_boost_level)
    )
    unlock_if("upgrade_junkie", total_upgrade_levels >= 10)
    unlock_if("upgrade_engineer", total_upgrade_levels >= 50)
    unlock_if("upgrade_architect", total_upgrade_levels >= 100)
    unlock_if("click_specialist", int(economy_state.click_upgrade_level) >= 10)
    unlock_if("crit_hunter", int(economy_state.crit_chance_level) >= 10)
    unlock_if("crit_master", int(economy_state.crit_power_level) >= 10)
    unlock_if("xp_runner", int(economy_state.xp_boost_level) >= 10)

    # Level milestones
    unlock_if("level_10", level >= 10)
    unlock_if("level_25", level >= 25)
    unlock_if("level_50", level >= 50)
    unlock_if("level_75", level >= 75)
    unlock_if("level_100", level >= 100)

    # Building milestones
    total_buildings = int(get_total_buildings_owned())
    for target, achievement_id in BUILDER_ACHIEVEMENT_MILESTONES:
        unlock_if(achievement_id, total_buildings >= int(target))
    unlock_if("first_reactor", int(economy_state.buildings.get("reactor", 0)) >= 1)
    unlock_if("first_time_lab", int(economy_state.buildings.get("time_lab", 0)) >= 1)

    # Prestige milestones
    unlock_if("first_prestige", int(economy_state.prestige_resets) >= 1)
    unlock_if("prestige_10", int(economy_state.prestige_points) >= 10)
    unlock_if("prestige_50", int(economy_state.prestige_points) >= 50)
    unlock_if("prestige_100", int(economy_state.prestige_points) >= 100)

    # CPS milestones (full CPS: passive + hand)
    total_cps_value = max(0.0, float(get_cps()) + float(get_hand_cps()))
    unlock_if("cps_1000", total_cps_value >= 1_000.0)
    unlock_if("cps_10000", total_cps_value >= 10_000.0)
    unlock_if("cps_100000", total_cps_value >= 100_000.0)

    # Shop achievements
    unlock_if("buy_all_songs", len(backpack["songs"]) == len(SONGS))
    unlock_if("buy_all_skins", len(backpack["skins"]) == len(SKINS))
    unlock_if("buy_all_backgrounds", len(backpack["backgrounds"]) == len(BACKGROUNDS))
    unlock_if(
        "collection_master",
        len(backpack["songs"]) == len(SONGS)
        and len(backpack["skins"]) == len(SKINS)
        and len(backpack["backgrounds"]) == len(BACKGROUNDS),
    )

    # Nagyapa achievement
    unlock_if("nagyapa", "nagyapazaszlo" in backpack["backgrounds"] and "hiller" in backpack["skins"])
    check_and_reward_prestige_milestones()

def unlock_achievement(achievement_id):
    """Unlock an achievement and show notification"""
    unlocked_achievements.add(achievement_id)
    achievement = ACHIEVEMENTS[achievement_id]
    play_sfx("achievement")
    queue_achievement_toast(achievement)
    notify(f"Achievement unlocked: {achievement['name']} - {achievement['description']}")
    save_game()

def open_achievements():
    """Open a polished achievements view with progress and filtering."""
    achievements_window = tk.Toplevel(root)
    apply_standard_modal_shell(achievements_window)
    achievements_window.title("Achievements")
    achievements_window.transient(root)
    achievements_window.geometry("620x700")
    achievements_window.minsize(520, 500)
    achievements_window.config(bg=UI_SURFACE)

    filter_state = {"mode": "all"}
    refresh_job = {"id": None}
    last_signature = {"value": None}
    current_completion_ratio = {"value": 0.0}
    filter_buttons = {}
    filter_labels = {"all": "All", "unlocked": "Unlocked", "locked": "Locked", "secret": "Secret"}
    filter_button_visible = {"secret": False}
    filter_order = ("all", "unlocked", "locked", "secret")
    stats_var = tk.StringVar(value="")
    mode_var = tk.StringVar(value="")

    header_card = tk.Frame(achievements_window, bg="white", relief=tk.GROOVE, borderwidth=1)
    header_card.pack(fill=tk.X, padx=12, pady=(12, 8))

    header_row = tk.Frame(header_card, bg="white")
    header_row.pack(fill=tk.X, padx=10, pady=(8, 4))
    tk.Label(
        header_row,
        text="🏆 Achievements",
        font=("Segoe UI", 14, "bold"),
        bg="white",
        fg=UI_TEXT_PRIMARY,
        anchor="w",
    ).pack(side=tk.LEFT)
    tk.Label(
        header_row,
        textvariable=mode_var,
        font=("Segoe UI", 9, "bold"),
        bg="white",
        fg="#475569",
        anchor="e",
    ).pack(side=tk.RIGHT)

    tk.Label(
        header_card,
        textvariable=stats_var,
        font=("Segoe UI", 10),
        bg="white",
        fg=UI_TEXT_MUTED,
        anchor="w",
    ).pack(fill=tk.X, padx=10, pady=(0, 6))

    progress_canvas = tk.Canvas(
        header_card,
        height=16,
        bg="#0f172a",
        highlightthickness=1,
        highlightbackground=UI_BORDER,
        borderwidth=0,
    )
    progress_canvas.pack(fill=tk.X, padx=10, pady=(0, 10))
    progress_fill_id = progress_canvas.create_rectangle(1, 1, 1, 15, fill="#22c55e", outline="")

    def _refresh_progress_bar(ratio=None):
        try:
            ratio_value = float(current_completion_ratio["value"] if ratio is None else ratio)
        except Exception:
            ratio_value = 0.0
        ratio_value = max(0.0, min(1.0, ratio_value))
        current_completion_ratio["value"] = ratio_value
        try:
            achievements_window.update_idletasks()
            width = max(2, int(progress_canvas.winfo_width()))
            height = max(2, int(progress_canvas.winfo_height()))
            fill_w = max(1, int((width - 2) * ratio_value))
            progress_canvas.coords(progress_fill_id, 1, 1, 1 + fill_w, height - 1)
        except Exception:
            pass

    filters_card = tk.Frame(achievements_window, bg="white", relief=tk.GROOVE, borderwidth=1)
    filters_card.pack(fill=tk.X, padx=12, pady=(0, 8))
    filter_row = tk.Frame(filters_card, bg="white")
    filter_row.pack(fill=tk.X, padx=10, pady=(8, 8))

    list_card = tk.Frame(achievements_window, bg="white", relief=tk.GROOVE, borderwidth=1)
    list_card.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 10))

    canvas = tk.Canvas(list_card, bg=UI_SURFACE, highlightthickness=0, borderwidth=0)
    scrollbar = ttk.Scrollbar(list_card, orient="vertical", command=canvas.yview)
    scrollable_frame = tk.Frame(canvas, bg=UI_SURFACE)
    scroll_window_id = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), pady=8)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 8), pady=8)

    def _all_entries():
        rows = []
        for achievement_id, achievement in ACHIEVEMENTS.items():
            rows.append(
                (
                    achievement_id,
                    achievement,
                    achievement_id in unlocked_achievements,
                )
            )
        return rows

    def _on_scrollable_configure(_event=None):
        try:
            canvas.configure(scrollregion=canvas.bbox("all"))
        except Exception:
            pass

    def _on_canvas_configure(event=None):
        if event is None:
            return
        try:
            canvas.itemconfigure(scroll_window_id, width=event.width)
        except Exception:
            pass

    def _on_mousewheel(event):
        steps = _mousewheel_steps_from_event(event)
        if steps != 0:
            canvas.yview_scroll(steps, "units")
        return "break"

    def _bind_scroll_events(widget):
        if widget is None:
            return
        try:
            widget.bind("<MouseWheel>", _on_mousewheel, add="+")
            widget.bind("<Button-4>", _on_mousewheel, add="+")
            widget.bind("<Button-5>", _on_mousewheel, add="+")
        except Exception:
            pass

    scrollable_frame.bind("<Configure>", _on_scrollable_configure)
    canvas.bind("<Configure>", _on_canvas_configure)
    for widget in (achievements_window, list_card, canvas, scrollable_frame):
        _bind_scroll_events(widget)
    progress_canvas.bind(
        "<Configure>",
        lambda _event: _refresh_progress_bar(),
        add="+",
    )

    def _refresh_filter_buttons(counts):
        mode = str(filter_state.get("mode", "all"))
        active_colors = {
            "all": ("#dbeafe", "#bfdbfe"),
            "unlocked": ("#dcfce7", "#bbf7d0"),
            "locked": ("#e2e8f0", "#cbd5e1"),
            "secret": ("#f5d0fe", "#e9d5ff"),
        }
        secret_count = max(0, int(counts.get("secret", 0)))
        secret_button = filter_buttons.get("secret")
        if secret_button is not None:
            should_show_secret = secret_count > 0
            is_visible_secret = bool(filter_button_visible.get("secret", False))
            if should_show_secret and not is_visible_secret:
                secret_button.pack(side=tk.LEFT, padx=(0, 6))
                filter_button_visible["secret"] = True
            elif (not should_show_secret) and is_visible_secret:
                secret_button.pack_forget()
                filter_button_visible["secret"] = False
                if mode == "secret":
                    filter_state["mode"] = "all"
                    mode = "all"

        for key in filter_order:
            button = filter_buttons.get(key)
            if button is None:
                continue
            if key == "secret" and not bool(filter_button_visible.get("secret", False)):
                continue
            base, hover = active_colors.get(key, ("#e2e8f0", "#cbd5e1"))
            try:
                button.config(text=f"{filter_labels.get(key, key)} ({int(counts.get(key, 0))})")
                style_action_button(button, normal_bg=base, hover_bg=hover)
                button.config(state=("disabled" if key == mode else "normal"))
            except Exception:
                pass

    def _render_achievement_rows(force=False):
        all_rows = _all_entries()
        tracked_rows = [row for row in all_rows if not is_hidden_achievement(row[0], row[1])]
        unlocked_rows = [row for row in tracked_rows if row[2]]
        locked_rows = [row for row in tracked_rows if not row[2]]
        secret_unlocked_rows = [row for row in all_rows if is_hidden_achievement(row[0], row[1]) and row[2]]
        counts = {
            "all": len(tracked_rows),
            "unlocked": len(unlocked_rows),
            "locked": len(locked_rows),
            "secret": len(secret_unlocked_rows),
        }
        mode = str(filter_state.get("mode", "all"))
        if mode == "secret" and int(counts.get("secret", 0)) <= 0:
            mode = "all"
            filter_state["mode"] = mode
        if mode == "unlocked":
            visible_rows = sorted(unlocked_rows, key=lambda row: str(row[1].get("name", "")).lower())
        elif mode == "secret":
            visible_rows = sorted(secret_unlocked_rows, key=lambda row: str(row[1].get("name", "")).lower())
        elif mode == "locked":
            visible_rows = sorted(locked_rows, key=lambda row: str(row[1].get("name", "")).lower())
        else:
            visible_rows = sorted(
                tracked_rows,
                key=lambda row: (
                    0 if row[2] else 1,
                    str(row[1].get("name", "")).lower(),
                ),
            )

        visible_signature = tuple(
            (row[0], bool(row[2]), bool(is_hidden_achievement(row[0], row[1])))
            for row in visible_rows
        )
        signature = (
            mode,
            tuple(sorted(achievement_id for achievement_id in unlocked_achievements if achievement_id in ACHIEVEMENTS)),
            visible_signature,
        )
        if (not force) and signature == last_signature["value"]:
            return
        last_signature["value"] = signature

        total = max(1, counts["all"])
        unlocked_count = counts["unlocked"]
        completion_ratio = max(0.0, min(1.0, unlocked_count / float(total)))
        current_completion_ratio["value"] = completion_ratio
        stats_var.set(
            f"Unlocked: {unlocked_count}/{counts['all']} ({completion_ratio * 100.0:.1f}%)"
        )
        mode_var.set(f"Showing: {filter_labels.get(mode, 'All')}")

        _refresh_filter_buttons(counts)

        for child in scrollable_frame.winfo_children():
            child.destroy()

        if not visible_rows:
            empty_label = tk.Label(
                scrollable_frame,
                text="No achievements in this filter.",
                font=("Segoe UI", 10, "bold"),
                bg=UI_SURFACE,
                fg=UI_TEXT_MUTED,
                anchor="w",
                justify=tk.LEFT,
            )
            empty_label.pack(fill=tk.X, padx=10, pady=(8, 8))
            _bind_scroll_events(empty_label)
        else:
            for achievement_id, achievement, unlocked in visible_rows:
                card_bg = "#ecfdf5" if unlocked else "#f1f5f9"
                border_color = "#86efac" if unlocked else "#cbd5e1"
                status_text = "UNLOCKED" if unlocked else "LOCKED"
                status_bg = "#16a34a" if unlocked else "#64748b"

                card = tk.Frame(
                    scrollable_frame,
                    bg=card_bg,
                    relief=tk.FLAT,
                    borderwidth=0,
                    highlightthickness=1,
                    highlightbackground=border_color,
                )
                card.pack(fill=tk.X, padx=8, pady=(0, 8))
                _bind_scroll_events(card)

                top_row = tk.Frame(card, bg=card_bg)
                top_row.pack(fill=tk.X, padx=10, pady=(8, 4))
                _bind_scroll_events(top_row)

                title_label = tk.Label(
                    top_row,
                    text=f"{achievement.get('icon', '🏆')}  {achievement.get('name', achievement_id)}",
                    font=("Segoe UI", 10, "bold"),
                    bg=card_bg,
                    fg=UI_TEXT_PRIMARY,
                    anchor="w",
                    justify=tk.LEFT,
                )
                title_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
                _bind_scroll_events(title_label)

                status_label = tk.Label(
                    top_row,
                    text=status_text,
                    font=("Segoe UI", 8, "bold"),
                    bg=status_bg,
                    fg="white",
                    padx=8,
                    pady=2,
                )
                status_label.pack(side=tk.RIGHT)
                _bind_scroll_events(status_label)

                desc_label = tk.Label(
                    card,
                    text=str(achievement.get("description", "")).strip(),
                    font=("Segoe UI", 9),
                    bg=card_bg,
                    fg=UI_TEXT_PRIMARY,
                    anchor="w",
                    justify=tk.LEFT,
                    wraplength=520,
                )
                desc_label.pack(fill=tk.X, padx=10, pady=(0, 8))
                _bind_scroll_events(desc_label)

        _refresh_progress_bar(completion_ratio)
        _on_scrollable_configure()

    def _set_filter(mode):
        mode_key = str(mode)
        if mode_key == "secret" and not bool(filter_button_visible.get("secret", False)):
            mode_key = "all"
        filter_state["mode"] = mode_key
        _render_achievement_rows(force=True)

    all_btn = tk.Button(filter_row, text="All", command=lambda: _set_filter("all"))
    all_btn.pack(side=tk.LEFT, padx=(0, 6))
    unlocked_btn = tk.Button(filter_row, text="Unlocked", command=lambda: _set_filter("unlocked"))
    unlocked_btn.pack(side=tk.LEFT, padx=(0, 6))
    locked_btn = tk.Button(filter_row, text="Locked", command=lambda: _set_filter("locked"))
    locked_btn.pack(side=tk.LEFT, padx=(0, 6))
    secret_btn = tk.Button(filter_row, text="Secret", command=lambda: _set_filter("secret"))
    filter_buttons = {
        "all": all_btn,
        "unlocked": unlocked_btn,
        "locked": locked_btn,
        "secret": secret_btn,
    }

    close_row = tk.Frame(achievements_window, bg=UI_SURFACE)
    close_row.pack(fill=tk.X, padx=12, pady=(0, 12))

    def _close_window():
        if refresh_job["id"] is not None:
            try:
                achievements_window.after_cancel(refresh_job["id"])
            except Exception:
                pass
            refresh_job["id"] = None
        try:
            achievements_window.destroy()
        except Exception:
            pass

    close_btn = tk.Button(close_row, text="Close", command=_close_window, width=UI_BUTTON_WIDTH_STANDARD)
    close_btn.pack(side=tk.RIGHT)
    style_action_button(close_btn, normal_bg="#e2e8f0", hover_bg="#cbd5e1")

    def _poll_for_updates():
        if not achievements_window.winfo_exists():
            return
        _render_achievement_rows(force=False)
        try:
            refresh_job["id"] = achievements_window.after(1000, _poll_for_updates)
        except Exception:
            refresh_job["id"] = None

    _set_filter("all")
    try:
        achievements_window.after(80, lambda: _refresh_progress_bar())
    except Exception:
        pass
    _poll_for_updates()
    achievements_window.protocol("WM_DELETE_WINDOW", _close_window)
    _bind_modal_shortcuts(achievements_window, close_action=_close_window, default_button=close_btn, focus_widget=close_btn)


def open_dimensions_menu():
    dimensions_window = tk.Toplevel(root)
    apply_standard_modal_shell(dimensions_window)
    dimensions_window.title("Dimensions")
    dimensions_window.transient(root)
    dimensions_window.config(bg="#edf4ff")
    try:
        dimensions_window.resizable(False, False)
    except Exception:
        pass

    summary_var = tk.StringVar(value="")
    hero_hint_var = tk.StringVar(value="")
    default_status_var = tk.StringVar(value="")
    chrono_status_var = tk.StringVar(value="")
    chrono_boosts_var = tk.StringVar(value="")
    chrono_tradeoffs_var = tk.StringVar(value="")
    chrono_gate_progress_var = tk.StringVar(value="")
    chrono_gate_note_var = tk.StringVar(value="")
    chrono_requirement_vars = [tk.StringVar(value="") for _ in range(4)]
    chrono_progress_ratio = {"value": 0.0}

    hero_card = tk.Frame(
        dimensions_window,
        bg="#0f172a",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#334155",
    )
    hero_card.pack(fill=tk.X, padx=12, pady=(12, 8))
    tk.Label(
        hero_card,
        text="Dimensions",
        font=("Segoe UI", 15, "bold"),
        bg="#0f172a",
        fg="#f8fafc",
        anchor="w",
    ).pack(fill=tk.X, padx=12, pady=(10, 2))
    tk.Label(
        hero_card,
        textvariable=summary_var,
        font=("Segoe UI", 10, "bold"),
        bg="#0f172a",
        fg="#bfdbfe",
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=12, pady=(0, 2))
    tk.Label(
        hero_card,
        textvariable=hero_hint_var,
        font=("Segoe UI", 9),
        bg="#0f172a",
        fg="#93c5fd",
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=12, pady=(0, 10))

    cards_frame = tk.Frame(dimensions_window, bg="#edf4ff")
    cards_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))

    default_card = tk.Frame(
        cards_frame,
        bg="#f8fbff",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#bfdbfe",
    )
    default_card.pack(fill=tk.X, pady=(0, 8))

    default_header = tk.Frame(default_card, bg="#f8fbff")
    default_header.pack(fill=tk.X, padx=10, pady=(8, 2))
    default_icon_label = tk.Label(default_header, bg="#f8fbff", borderwidth=0, highlightthickness=0)
    default_icon_label.pack(side=tk.LEFT, padx=(0, 8))
    _set_status_icon_label(default_icon_label, "summary", bg="#f8fbff")
    tk.Label(
        default_header,
        text="Default Dimension",
        font=("Segoe UI", 11, "bold"),
        bg="#f8fbff",
        fg="#0f172a",
        anchor="w",
    ).pack(side=tk.LEFT, fill=tk.X, expand=True)
    default_status_pill = tk.Label(
        default_header,
        text="",
        font=("Segoe UI", 8, "bold"),
        bg="#dbeafe",
        fg="#1d4ed8",
        padx=8,
        pady=2,
    )
    default_status_pill.pack(side=tk.RIGHT)

    tk.Label(
        default_card,
        text="Calm, stable, and always available. No stat modifiers.",
        font=("Segoe UI", 9),
        bg="#f8fbff",
        fg=UI_TEXT_MUTED,
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=10, pady=(0, 2))
    default_status_label = tk.Label(
        default_card,
        textvariable=default_status_var,
        font=("Segoe UI", 9),
        bg="#f8fbff",
        fg="#1e3a8a",
        justify=tk.LEFT,
        anchor="w",
    )
    default_status_label.pack(fill=tk.X, padx=10, pady=(0, 6))
    default_action_btn = tk.Button(default_card, text="Enter", width=22)
    default_action_btn.pack(anchor="e", padx=10, pady=(0, 8))
    style_action_button(default_action_btn, normal_bg="#dbeafe", hover_bg="#bfdbfe")

    chrono_card = tk.Frame(
        cards_frame,
        bg="#f9f7ff",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#c4b5fd",
    )
    chrono_card.pack(fill=tk.X)

    chrono_header = tk.Frame(chrono_card, bg="#f9f7ff")
    chrono_header.pack(fill=tk.X, padx=10, pady=(8, 2))
    chrono_icon_label = tk.Label(chrono_header, bg="#f9f7ff", borderwidth=0, highlightthickness=0)
    chrono_icon_label.pack(side=tk.LEFT, padx=(0, 8))
    _set_status_icon_label(chrono_icon_label, "dimension_paradox", bg="#f9f7ff")
    tk.Label(
        chrono_header,
        text="Paradoxon Dimenzió",
        font=("Segoe UI", 11, "bold"),
        bg="#f9f7ff",
        fg="#312e81",
        anchor="w",
    ).pack(side=tk.LEFT, fill=tk.X, expand=True)
    chrono_status_pill = tk.Label(
        chrono_header,
        text="",
        font=("Segoe UI", 8, "bold"),
        bg="#ede9fe",
        fg="#6d28d9",
        padx=8,
        pady=2,
    )
    chrono_status_pill.pack(side=tk.RIGHT)

    chrono_status_label = tk.Label(
        chrono_card,
        textvariable=chrono_status_var,
        font=("Segoe UI", 9),
        bg="#f9f7ff",
        fg="#5b21b6",
        justify=tk.LEFT,
        anchor="w",
    )
    chrono_status_label.pack(fill=tk.X, padx=10, pady=(0, 4))

    effects_box = tk.Frame(
        chrono_card,
        bg="#f5f3ff",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#ddd6fe",
    )
    effects_box.pack(fill=tk.X, padx=10, pady=(0, 6))
    tk.Label(
        effects_box,
        text="Dimension Effects",
        font=("Segoe UI", 9, "bold"),
        bg="#f5f3ff",
        fg="#312e81",
        anchor="w",
    ).pack(fill=tk.X, padx=8, pady=(6, 0))
    tk.Label(
        effects_box,
        textvariable=chrono_boosts_var,
        font=("Segoe UI", 9),
        bg="#f5f3ff",
        fg="#166534",
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=8, pady=(2, 0))
    tk.Label(
        effects_box,
        textvariable=chrono_tradeoffs_var,
        font=("Segoe UI", 9),
        bg="#f5f3ff",
        fg="#b45309",
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=8, pady=(1, 6))

    progress_box = tk.Frame(
        chrono_card,
        bg="#f5f3ff",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#ddd6fe",
    )
    progress_box.pack(fill=tk.X, padx=10, pady=(0, 6))
    tk.Label(
        progress_box,
        textvariable=chrono_gate_progress_var,
        font=("Segoe UI", 9, "bold"),
        bg="#f5f3ff",
        fg="#4338ca",
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=8, pady=(6, 3))
    chrono_progress_canvas = tk.Canvas(
        progress_box,
        height=14,
        bg="#e2e8f0",
        highlightthickness=1,
        highlightbackground="#cbd5e1",
        borderwidth=0,
    )
    chrono_progress_canvas.pack(fill=tk.X, padx=8, pady=(0, 6))
    chrono_progress_fill_id = chrono_progress_canvas.create_rectangle(1, 1, 1, 13, fill="#8b5cf6", outline="")

    requirements_box = tk.Frame(
        chrono_card,
        bg="#f5f3ff",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#ddd6fe",
    )
    requirements_box.pack(fill=tk.X, padx=10, pady=(0, 6))
    tk.Label(
        requirements_box,
        text="Time Gate Requirements",
        font=("Segoe UI", 9, "bold"),
        bg="#f5f3ff",
        fg="#312e81",
        anchor="w",
    ).pack(fill=tk.X, padx=8, pady=(6, 2))

    requirement_icon_labels = []
    requirement_text_labels = []
    for idx in range(4):
        req_row = tk.Frame(requirements_box, bg="#f5f3ff")
        req_row.pack(fill=tk.X, padx=8, pady=(1, 1))
        req_icon = tk.Label(req_row, bg="#f5f3ff", borderwidth=0, highlightthickness=0)
        req_icon.pack(side=tk.LEFT, padx=(0, 6))
        _set_status_icon_label(req_icon, "sync_stale", bg="#f5f3ff")
        req_label = tk.Label(
            req_row,
            textvariable=chrono_requirement_vars[idx],
            font=("Segoe UI", 9),
            bg="#f5f3ff",
            fg=UI_TEXT_MUTED,
            justify=tk.LEFT,
            anchor="w",
        )
        req_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        requirement_icon_labels.append(req_icon)
        requirement_text_labels.append(req_label)

    chrono_gate_note_label = tk.Label(
        chrono_card,
        textvariable=chrono_gate_note_var,
        font=("Segoe UI", 8, "bold"),
        bg="#f9f7ff",
        fg="#6d28d9",
        justify=tk.LEFT,
        anchor="w",
    )
    chrono_gate_note_label.pack(fill=tk.X, padx=10, pady=(0, 4))

    chrono_action_btn = tk.Button(chrono_card, text="Locked", width=28)
    chrono_action_btn.pack(anchor="e", padx=10, pady=(0, 8))
    style_action_button(chrono_action_btn, normal_bg="#ede9fe", hover_bg="#ddd6fe")

    controls_row = tk.Frame(dimensions_window, bg="#edf4ff")
    controls_row.pack(fill=tk.X, padx=12, pady=(0, 12))
    close_btn = tk.Button(controls_row, text="Close", width=UI_BUTTON_WIDTH_STANDARD, command=dimensions_window.destroy)
    close_btn.pack(side=tk.RIGHT)
    style_action_button(close_btn, normal_bg="#e2e8f0", hover_bg="#cbd5e1")

    def _set_status_pill(label_widget, text, bg_color, fg_color):
        try:
            label_widget.config(text=text, bg=bg_color, fg=fg_color)
        except Exception:
            pass

    def _signed_percent(multiplier):
        delta = (float(multiplier) - 1.0) * 100.0
        if abs(delta) < 0.01:
            return "0%"
        sign = "+" if delta > 0 else ""
        return f"{sign}{delta:.0f}%"

    def _refresh_chrono_progress_bar():
        try:
            chrono_progress_canvas.update_idletasks()
            canvas_w = max(2, int(chrono_progress_canvas.winfo_width()))
            canvas_h = max(2, int(chrono_progress_canvas.winfo_height()))
            ratio = max(0.0, min(1.0, float(chrono_progress_ratio["value"])))
            fill_w = max(1, int((canvas_w - 2) * ratio))
            chrono_progress_canvas.coords(chrono_progress_fill_id, 1, 1, 1 + fill_w, canvas_h - 1)
            fill_color = _blend_color("#f59e0b", "#22c55e", ratio)
            chrono_progress_canvas.itemconfig(chrono_progress_fill_id, fill=fill_color, outline="")
        except Exception:
            pass

    def _set_gate_requirement_sections_visible(visible):
        widgets = (progress_box, requirements_box)
        if visible:
            for widget in widgets:
                if not widget.winfo_manager():
                    widget.pack(fill=tk.X, padx=10, pady=(0, 6))
        else:
            for widget in widgets:
                if widget.winfo_manager():
                    widget.pack_forget()

    def _open_chrono_gate():
        gate_view = evaluate_dimension_gate_requirements(
            CHRONO_RIFT_ID,
            buildings=economy_state.buildings,
            prestige_resets=int(economy_state.prestige_resets),
            available_pp=int(get_prestige_points_available()),
        )
        gate_cost_pp = int(gate_view.get("gate_cost_pp", 0))
        if not bool(gate_view.get("all_met", False)):
            notify("Paradoxon Dimenzió gate requirements are not met yet.")
            _refresh_view()
            return
        if get_prestige_points_available() < gate_cost_pp:
            notify(f"Not enough PP to open the Time Gate ({format_pp(gate_cost_pp)} needed).")
            _refresh_view()
            return

        economy_state.prestige_spent_points = int(max(0, int(economy_state.prestige_spent_points)) + gate_cost_pp)
        _normalize_prestige_shop_state()

        state_block = normalize_dimension_state(dimensions_state)
        unlocked = set(state_block.get("unlocked_dimension_ids", [DEFAULT_DIMENSION_ID]))
        opened = set(state_block.get("opened_gate_ids", []))
        unlocked.add(CHRONO_RIFT_ID)
        opened.add(CHRONO_RIFT_ID)
        state_block["unlocked_dimension_ids"] = list(unlocked)
        state_block["opened_gate_ids"] = list(opened)
        _set_dimensions_state(state_block)

        notify(f"Time Gate opened: Paradoxon Dimenzió unlocked for {format_pp(gate_cost_pp)}.")
        update_display(force_panel_refresh=True)
        save_game()
        _refresh_view()

    def _enter_dimension(dim_id):
        changed = _set_active_dimension(dim_id, notify_player=False)
        if changed:
            notify(f"Entered {_active_dimension_name()}.")
        _refresh_view()

    def _refresh_view():
        current_state = normalize_dimension_state(dimensions_state)
        active_id = str(current_state.get("active_dimension_id", DEFAULT_DIMENSION_ID))
        available_pp = int(get_prestige_points_available())
        summary_var.set(
            f"Current: {_active_dimension_name()}  |  Available PP: {format_pp(available_pp)}"
        )
        hero_hint_var.set("Open a gate once, then switch dimensions for free at any time.")

        if active_id == DEFAULT_DIMENSION_ID:
            default_status_var.set("You are currently in the Default Dimension.")
            _set_status_pill(default_status_pill, "ACTIVE", "#dcfce7", "#166534")
            default_action_btn.config(text="Current", state="disabled", command=lambda: None)
        else:
            default_status_var.set("Always unlocked. Enter anytime.")
            _set_status_pill(default_status_pill, "HOME", "#dbeafe", "#1d4ed8")
            default_action_btn.config(
                text="Enter Default Dimension",
                state="normal",
                command=lambda: _enter_dimension(DEFAULT_DIMENSION_ID),
            )

        chrono_definition = get_dimension_definition(CHRONO_RIFT_ID) or {}
        chrono_modifiers = chrono_definition.get("modifiers", {})
        chrono_boosts_var.set(
            f"Boosts: Passive CPS {_signed_percent(chrono_modifiers.get('passive_cps_multiplier', 1.0))}, "
            f"XP gain {_signed_percent(chrono_modifiers.get('xp_gain_multiplier', 1.0))}"
        )
        chrono_tradeoffs_var.set(
            f"Tradeoffs: Click value {_signed_percent(chrono_modifiers.get('click_value_multiplier', 1.0))}, "
            f"prices {_signed_percent(chrono_modifiers.get('purchase_cost_multiplier', 1.0))}"
        )
        chrono_gate_view = evaluate_dimension_gate_requirements(
            CHRONO_RIFT_ID,
            buildings=economy_state.buildings,
            prestige_resets=int(economy_state.prestige_resets),
            available_pp=available_pp,
        )
        checks = list(chrono_gate_view.get("checks", []))
        met_count = sum(1 for check in checks if bool(check.get("met", False)))
        readiness_parts = []
        for check in checks:
            required = int(max(0, check.get("required", 0)))
            current = int(max(0, check.get("current", 0)))
            if required <= 0:
                readiness_parts.append(1.0)
            else:
                readiness_parts.append(min(1.0, current / float(required)))
        readiness_ratio = (sum(readiness_parts) / len(readiness_parts)) if readiness_parts else 0.0
        chrono_progress_ratio["value"] = readiness_ratio
        chrono_gate_progress_var.set(
            f"Gate readiness: {int(round(readiness_ratio * 100.0))}% ({met_count}/{max(1, len(checks))} ready)"
        )
        _refresh_chrono_progress_bar()

        for idx, text_var in enumerate(chrono_requirement_vars):
            if idx >= len(checks):
                text_var.set("")
                _set_status_icon_label(requirement_icon_labels[idx], "sync_stale", bg="#f5f3ff")
                requirement_text_labels[idx].config(fg=UI_TEXT_MUTED)
                continue
            check = checks[idx]
            label = str(check.get("label", "Requirement"))
            current = int(max(0, check.get("current", 0)))
            required = int(max(0, check.get("required", 0)))
            met = bool(check.get("met", False))
            if met:
                text_var.set(f"{label}: {format_cookies(current)}/{format_cookies(required)} ready")
            else:
                missing = max(0, required - current)
                if str(check.get("key", "")) == "available_pp":
                    text_var.set(
                        f"{label}: {format_cookies(current)}/{format_cookies(required)} ({format_cookies(missing)} more PP)"
                    )
                else:
                    text_var.set(
                        f"{label}: {format_cookies(current)}/{format_cookies(required)} ({format_cookies(missing)} more)"
                    )
            _set_status_icon_label(
                requirement_icon_labels[idx],
                "sync_live" if met else "sync_stale",
                bg="#f5f3ff",
            )
            requirement_text_labels[idx].config(fg="#166534" if met else UI_TEXT_MUTED)

        chrono_unlocked = CHRONO_RIFT_ID in set(current_state.get("unlocked_dimension_ids", []))
        if chrono_unlocked:
            _set_gate_requirement_sections_visible(False)
            chrono_gate_note_var.set("Time Gate opened. Switching is free.")
            if active_id == CHRONO_RIFT_ID:
                chrono_status_var.set("Paradoxon Dimenzió is currently active.")
                _set_status_pill(chrono_status_pill, "ACTIVE", "#dcfce7", "#166534")
                chrono_action_btn.config(text="Current Dimension", state="disabled", command=lambda: None)
            else:
                chrono_status_var.set("Paradoxon Dimenzió unlocked. You can enter now.")
                _set_status_pill(chrono_status_pill, "UNLOCKED", "#ddd6fe", "#5b21b6")
                chrono_action_btn.config(
                    text="Enter Paradoxon Dimenzió",
                    state="normal",
                    command=lambda: _enter_dimension(CHRONO_RIFT_ID),
                )
        else:
            _set_gate_requirement_sections_visible(True)
            gate_cost_pp = int(chrono_gate_view.get("gate_cost_pp", 0))
            if bool(chrono_gate_view.get("all_met", False)):
                chrono_status_var.set("All requirements met. Open the gate to unlock this dimension.")
                chrono_gate_note_var.set("One-time cost. Future entries are free.")
                _set_status_pill(chrono_status_pill, "READY", "#dcfce7", "#166534")
                chrono_action_btn.config(
                    text=f"Open Time Gate ({format_pp(gate_cost_pp)})",
                    state="normal",
                    command=_open_chrono_gate,
                )
            else:
                chrono_status_var.set("Progress further to unlock the Time Gate.")
                chrono_gate_note_var.set(f"Gate cost: {format_pp(gate_cost_pp)}")
                _set_status_pill(chrono_status_pill, "LOCKED", "#fee2e2", "#b91c1c")
                chrono_action_btn.config(
                    text=f"Time Gate Locked ({format_pp(gate_cost_pp)})",
                    state="disabled",
                    command=lambda: None,
                )

    chrono_progress_canvas.bind("<Configure>", lambda _event: _refresh_chrono_progress_bar(), add="+")
    _refresh_view()
    _bind_modal_shortcuts(
        dimensions_window,
        close_action=dimensions_window.destroy,
        default_button=default_action_btn,
        focus_widget=default_action_btn,
    )
    auto_fit_toplevel_to_content(dimensions_window, min_width=700, min_height=570)


def open_credits():
    """Open credits window."""
    credits_window = tk.Toplevel(root)
    apply_standard_modal_shell(credits_window)
    credits_window.title("Credits")
    credits_window.transient(root)
    credits_window.config(bg=UI_SURFACE)

    header = tk.Label(credits_window, text="Credits", font=("Segoe UI", 14, "bold"), bg=UI_SURFACE, fg=UI_TEXT_PRIMARY)
    header.pack(pady=(12, 8))

    subtitle = tk.Label(
        credits_window,
        text=APP_DISPLAY_NAME,
        font=("Segoe UI", 10, "italic"),
        fg="#455a64",
        bg=UI_SURFACE,
    )
    subtitle.pack(pady=(0, 10))

    credits_text = (
        "Programming\n"
        "Big A, Codex and GHC\n\n"
        "Ideas\n"
        "Big P, Big C, Big Z, Big L, Small B\n\n"
        "Special thanks\n"
        "Playtesters\n"
        "Big Gy, Big L, Big Z"
    )
    body = tk.Label(
        credits_window,
        text=credits_text,
        justify=tk.CENTER,
        font=("Segoe UI", 10),
        bg=UI_SURFACE,
        fg=UI_TEXT_PRIMARY,
    )
    body.pack(padx=16, pady=(0, 14))

    close_btn = tk.Button(
        credits_window,
        text="Close",
        command=credits_window.destroy,
        width=UI_BUTTON_WIDTH_STANDARD,
        bg="#eeeeee",
    )
    close_btn.pack(pady=(0, 12))
    style_action_button(close_btn, normal_bg="#e2e8f0", hover_bg="#cbd5e1")

    _bind_modal_shortcuts(credits_window, close_action=credits_window.destroy, default_button=close_btn, focus_widget=close_btn)
    auto_fit_toplevel_to_content(credits_window, min_width=360, min_height=260)


def reset_save_data():
    """Reset persistent progress to a clean new run state."""
    global economy_state, passive_cps_buffer, level, current_xp, xp_for_next_level
    global backpack, current_song, current_skin, current_background, unlocked_achievements
    global completed_quests, claimed_prestige_milestones, active_quests, quest_completion_counts
    global secret_song_revealed
    global merchant_active, scheduled_save_job, ui_panel_refresh_job, click_ui_refresh_job
    global cookie_counter_fast_job, last_cookie_counter_fast_refresh_ts
    global achievement_check_job, last_achievement_check_ts
    global last_click_ui_refresh_ts, last_click_panel_refresh_ts
    global rift_event_job, rift_event_next_due_ts, rift_event_modal_open
    global crit_frenzy_until_ts, festival_until_ts, nagyapa_blessing_until_ts, xp_frenzy_until_ts
    global bad_luck_purchases_remaining, level_click_burst_until_ts, level_cps_burst_until_ts, rift_overdrive_until_ts
    global chrono_shards, chrono_shop_levels
    global momentum_value, momentum_last_update_ts, momentum_last_click_ts
    global playfab_last_submitted_score, playfab_last_submitted_score_hi, playfab_last_submitted_score_lo
    global playfab_last_submitted_cps, playfab_last_submitted_playtime
    global playfab_last_submitted_level, playfab_last_submitted_prestige, playfab_last_submitted_achievements
    global playfab_cached_leaderboard_entries, playfab_cached_around_entries, playfab_cached_me_entry
    global playfab_cached_score_hi_by_player, playfab_cached_score_lo_by_player
    global playfab_cached_cps_by_player, playfab_cached_level_by_player
    global playfab_cached_prestige_by_player, playfab_cached_achievements_by_player
    global playfab_cached_playtime_by_player
    global playfab_cached_updated_by_player
    global playfab_live_player_count, playfab_live_player_last_calc_ts
    global playfab_last_sync_status, playfab_last_sync_error, playfab_last_leaderboard_sync_ts
    global playfab_last_success_sync_ts, playfab_next_sync_due_ts, playfab_sync_fail_streak
    global playfab_local_last_saved_ts, playfab_cloud_status, playfab_cloud_last_error
    global playfab_cloud_last_uploaded_hash, playfab_cloud_last_uploaded_ts, playfab_cloud_pull_done
    global playfab_cloud_remote_newer_available, playfab_cloud_remote_saved_ts
    global playfab_first_billion_state, playfab_first_billion_announced_id
    global last_xp_bar_refresh_ts, xp_display_progress_ratio, xp_display_level, xp_bar_anim_job
    global xp_last_target_progress_ratio, xp_gain_burst_until_ts, xp_gain_burst_strength
    global xp_gain_burst_from_ratio, xp_gain_burst_to_ratio
    global xp_gain_indicator_strength, xp_gain_indicator_center_ratio, xp_gain_indicator_last_ts
    global save_backup_last_ts
    global buy_mode, pinned_purchase_keys
    global compact_ui_enabled, compact_activity_expanded, shop_sidebar_collapsed
    global save_status_last_success_ts, save_status_state, save_status_last_error
    global offline_summary_pending
    global starter_playlist_active
    global daily_reward_streak_days, daily_reward_last_claim_date
    global reactor_split_migration_done
    global dimension_profiles, dimension_entered_ids

    warning = (
        "Reset save and start over?\n\n"
        "This deletes progress: cookies, upgrades, buildings, prestige, inventory, and achievements."
    )
    try:
        confirmed = ask_themed_yes_no(
            "Reset Save",
            warning,
            parent=root,
            yes_text="Reset",
            no_text="Cancel",
            icon="⚠️",
            accent="#ef4444",
        )
    except Exception:
        confirmed = False
    if not confirmed:
        return False

    _destroy_achievement_toast()
    achievement_toast_queue.clear()
    _destroy_level_up_overlay()
    level_up_overlay_queue.clear()

    for job_name in (
        "scheduled_save_job",
        "ui_panel_refresh_job",
        "achievement_check_job",
        "click_ui_refresh_job",
        "cookie_counter_fast_job",
        "rift_event_job",
        "xp_bar_anim_job",
    ):
        job_id = globals().get(job_name)
        try:
            if job_id is not None:
                root.after_cancel(job_id)
        except Exception:
            pass
        globals()[job_name] = None
    last_achievement_check_ts = 0.0
    last_click_ui_refresh_ts = 0.0
    last_click_panel_refresh_ts = 0.0
    last_cookie_counter_fast_refresh_ts = 0.0
    click_rate_tracker.reset()

    economy_state = economy_engine.default_player_state()
    _set_dimensions_state(None)
    passive_cps_buffer = 0.0
    passive_income_accumulator.set_fractional_buffer(0.0)
    passive_income_accumulator.reset()
    level = 1
    current_xp = 0
    xp_for_next_level = calculate_xp_for_level(level)
    unlocked_achievements = set()
    completed_quests = set()
    claimed_prestige_milestones = set()
    active_quests = {}
    quest_completion_counts = {}

    backpack = {
        "songs": set(),
        "skins": {"cookie"},
        "backgrounds": {"white"},
    }
    secret_song_revealed = False
    _ensure_default_free_songs_owned()
    sequence = _starter_playlist_sequence()
    starter_playlist_active = len(sequence) >= 2
    current_song = sequence[0] if sequence else None
    current_skin = "cookie"
    current_background = "white"
    buy_mode = "x1"
    pinned_purchase_keys = set()
    compact_ui_enabled = False
    compact_activity_expanded = False
    shop_sidebar_collapsed = False
    _set_buy_mode_status_text(buy_mode)
    merchant_active = False
    crit_frenzy_until_ts = 0.0
    festival_until_ts = 0.0
    nagyapa_blessing_until_ts = 0.0
    xp_frenzy_until_ts = 0.0
    bad_luck_purchases_remaining = 0
    level_click_burst_until_ts = 0.0
    level_cps_burst_until_ts = 0.0
    rift_overdrive_until_ts = 0.0
    chrono_shards = 0
    chrono_shop_levels = {}
    rift_event_next_due_ts = 0.0
    rift_event_modal_open = False
    momentum_value = 0.0
    momentum_last_update_ts = time.time()
    momentum_last_click_ts = momentum_last_update_ts
    _set_playtime_base_seconds(0.0)
    playfab_last_submitted_score = 0
    playfab_last_submitted_score_hi = 0
    playfab_last_submitted_score_lo = 0
    playfab_last_submitted_cps = 0
    playfab_last_submitted_level = 0
    playfab_last_submitted_prestige = 0
    playfab_last_submitted_achievements = 0
    playfab_last_submitted_playtime = 0
    playfab_cached_leaderboard_entries = []
    playfab_cached_around_entries = []
    playfab_cached_me_entry = None
    playfab_cached_score_hi_by_player = {}
    playfab_cached_score_lo_by_player = {}
    playfab_cached_cps_by_player = {}
    playfab_cached_level_by_player = {}
    playfab_cached_prestige_by_player = {}
    playfab_cached_achievements_by_player = {}
    playfab_cached_playtime_by_player = {}
    playfab_cached_updated_by_player = {}
    playfab_live_player_count = 0
    playfab_live_player_last_calc_ts = 0.0
    playfab_last_sync_error = ""
    playfab_last_sync_status = "Connecting to online features..."
    playfab_last_leaderboard_sync_ts = 0.0
    playfab_last_success_sync_ts = 0.0
    playfab_next_sync_due_ts = 0.0
    playfab_sync_fail_streak = 0
    playfab_local_last_saved_ts = 0.0
    playfab_cloud_status = "Cloud backup not synced yet."
    playfab_cloud_last_error = ""
    playfab_cloud_last_uploaded_hash = ""
    playfab_cloud_last_uploaded_ts = 0.0
    last_xp_bar_refresh_ts = 0.0
    xp_display_progress_ratio = 0.0
    xp_display_level = 1
    xp_last_target_progress_ratio = 0.0
    xp_gain_burst_until_ts = 0.0
    xp_gain_burst_strength = 0.0
    xp_gain_burst_from_ratio = 0.0
    xp_gain_burst_to_ratio = 0.0
    xp_gain_indicator_strength = 0.0
    xp_gain_indicator_center_ratio = 0.0
    xp_gain_indicator_last_ts = 0.0
    save_backup_last_ts = 0.0
    save_status_last_success_ts = 0.0
    save_status_state = "idle"
    save_status_last_error = ""
    playfab_cloud_pull_done = False
    playfab_cloud_remote_newer_available = False
    playfab_cloud_remote_saved_ts = 0.0
    offline_summary_pending = None
    daily_reward_streak_days = 0
    daily_reward_last_claim_date = ""
    time_lab_purchase_count = 0
    time_lab_ownership_confirmed = False
    reactor_split_migration_done = True
    dimension_profiles = {DEFAULT_DIMENSION_ID: _capture_active_dimension_profile_payload()}
    dimension_entered_ids = {DEFAULT_DIMENSION_ID}
    playfab_first_billion_state = {
        "achieved": False,
        "player_id": "",
        "display_name": "",
        "score": 0,
        "updated_ts": 0,
    }
    playfab_first_billion_announced_id = ""
    _reset_playfab_session()

    try:
        _set_merchant_widgets_visible(False)
    except Exception:
        pass
    _apply_compact_ui_layout(force=True)
    _apply_shop_sidebar_layout(force=True)
    if merchant_amount_entry is not None:
        try:
            merchant_amount_entry.delete(0, tk.END)
        except Exception:
            pass

    sync_legacy_economy_fields()
    clear_active_vfx()

    try:
        apply_background("white", silent=True, persist=False)
    except Exception:
        pass
    try:
        apply_skin("cookie", silent=True, persist=False)
    except Exception:
        pass

    try:
        pygame.mixer.music.stop()
    except Exception:
        pass
    _start_music_from_current_state(force=True)

    update_xp_bar()
    update_display(force_panel_refresh=True)
    refresh_pinned_purchase_layout()

    for save_path in (SAVE_FILE, SAVE_BACKUP_FILE):
        try:
            if os.path.exists(save_path):
                os.remove(save_path)
        except Exception:
            pass
    save_game()
    notify("Save reset complete. Fresh run started.")
    return True


def _collect_self_destruct_targets():
    targets = [
        {
            "label": "Player data folder",
            "path": os.path.abspath(USER_DATA_DIR),
            "delete_after_exit": False,
        }
    ]

    legacy_local_save = os.path.abspath(LEGACY_SAVE_FILE)
    if os.path.exists(legacy_local_save):
        targets.append(
            {
                "label": "Legacy local save file",
                "path": legacy_local_save,
                "delete_after_exit": False,
            }
        )

    if getattr(sys, "frozen", False):
        exe_path = _current_exe_path()
        if exe_path:
            exe_path = os.path.abspath(exe_path)
            targets.append(
                {
                    "label": "Game executable",
                    "path": exe_path,
                    "delete_after_exit": True,
                }
            )
            exe_dir = os.path.dirname(exe_path)
            for candidate_name in (
                "backgrounds",
                "skins",
                "songs",
                "sounds",
                "economy_config.json",
                "build_info.json",
                "CHANGELOG.md",
                "update_manifest.json",
                "game_icon.ico",
                "game_icon.png",
            ):
                candidate_path = os.path.join(exe_dir, candidate_name)
                if os.path.exists(candidate_path):
                    targets.append(
                        {
                            "label": "Bundled game file" if os.path.isfile(candidate_path) else "Bundled game folder",
                            "path": os.path.abspath(candidate_path),
                            "delete_after_exit": True,
                        }
                    )

    deduped = {}
    for item in targets:
        abs_path = os.path.abspath(str(item.get("path", "")))
        if not abs_path:
            continue
        existing = deduped.get(abs_path, {})
        deduped[abs_path] = {
            "label": str(item.get("label", existing.get("label", "Game file"))),
            "path": abs_path,
            "delete_after_exit": bool(item.get("delete_after_exit", False) or existing.get("delete_after_exit", False)),
        }
    return list(deduped.values())


def _self_destruct_targets_text(targets):
    rows = []
    for item in targets:
        suffix = " (deleted after app closes)" if bool(item.get("delete_after_exit", False)) else ""
        rows.append(f"- {item.get('label', 'Game file')}: {item.get('path', '')}{suffix}")
    return "\n".join(rows)


def _self_destruct_path_allowed(path):
    abs_path = os.path.abspath(str(path or ""))
    if not abs_path:
        return False
    allowed_roots = {
        os.path.abspath(USER_DATA_DIR),
        os.path.abspath(os.path.dirname(LEGACY_SAVE_FILE) or "."),
    }
    if getattr(sys, "frozen", False):
        exe_path = _current_exe_path()
        if exe_path:
            allowed_roots.add(os.path.abspath(os.path.dirname(exe_path)))

    for root_path in allowed_roots:
        if abs_path == root_path:
            return True
        if abs_path.startswith(root_path + os.sep):
            return True
    return False


def _open_self_destruct_confirm_dialog(parent, targets):
    phrase = "DELETE KUKI"
    host = parent if parent is not None else root
    result = {"ok": False}
    target_text = _self_destruct_targets_text(targets)

    dialog = tk.Toplevel(host)
    apply_standard_modal_shell(dialog)
    dialog.title("Confirm Self-Destruct")
    dialog.transient(host)
    dialog.resizable(False, False)

    card = tk.Frame(dialog, bg=MODAL_CARD_BG, highlightthickness=1, highlightbackground=MODAL_BORDER)
    card.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

    tk.Label(
        card,
        text="⚠️ Permanent Delete",
        font=("Segoe UI", 11, "bold"),
        bg=MODAL_CARD_BG,
        fg="#fecaca",
    ).pack(anchor="w", padx=12, pady=(10, 4))
    tk.Label(
        card,
        text="The following items will be deleted:",
        font=("Segoe UI", 9),
        bg=MODAL_CARD_BG,
        fg=MODAL_TEXT_MUTED,
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=12, pady=(0, 4))

    list_box = tk.Text(card, height=11, width=84, wrap=tk.WORD, bg="#0b1220", fg="#e2e8f0")
    list_box.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))
    list_box.insert("1.0", target_text or "- No files selected.")
    list_box.config(state="disabled")

    tk.Label(
        card,
        text=f"Type {phrase} to confirm:",
        font=("Segoe UI", 9, "bold"),
        bg=MODAL_CARD_BG,
        fg=MODAL_TEXT,
        anchor="w",
    ).pack(fill=tk.X, padx=12, pady=(0, 4))
    typed_var = tk.StringVar(value="")
    typed_entry = tk.Entry(card, textvariable=typed_var, width=28, justify="center")
    typed_entry.pack(anchor="w", padx=12, pady=(0, 8))

    button_row = tk.Frame(card, bg=MODAL_CARD_BG)
    button_row.pack(fill=tk.X, padx=12, pady=(0, 10))

    destroy_btn = tk.Button(
        button_row,
        text="Delete Forever",
        state="disabled",
        bg="#fecaca",
        fg="#7f1d1d",
        activebackground="#fca5a5",
        command=lambda: _on_accept(),
        width=15,
    )
    destroy_btn.pack(side=tk.LEFT)
    cancel_btn = tk.Button(
        button_row,
        text="Cancel",
        bg="#e2e8f0",
        fg=UI_TEXT_PRIMARY,
        command=dialog.destroy,
        width=12,
    )
    cancel_btn.pack(side=tk.RIGHT)
    style_action_button(destroy_btn, normal_bg="#fecaca", hover_bg="#fca5a5")
    style_action_button(cancel_btn, normal_bg="#e2e8f0", hover_bg="#cbd5e1")

    def _sync_state(*_args):
        if str(typed_var.get() or "").strip().upper() == phrase:
            destroy_btn.config(state="normal")
        else:
            destroy_btn.config(state="disabled")

    def _on_accept():
        result["ok"] = True
        dialog.destroy()

    typed_var.trace_add("write", _sync_state)
    _sync_state()

    try:
        typed_entry.focus_force()
    except Exception:
        pass
    dialog.grab_set()
    dialog.wait_window()
    return bool(result["ok"])


def _launch_self_destruct_cleanup_script(paths):
    delete_paths = [os.path.abspath(str(path)) for path in paths if str(path or "").strip()]
    if not delete_paths:
        return False

    try:
        if os.name == "nt":
            script_path = os.path.join(tempfile.gettempdir(), f"{APP_ID}_self_destruct.cmd")
            lines = [
                "@echo off",
                "setlocal",
                "ping 127.0.0.1 -n 4 >nul",
            ]
            for path in sorted(delete_paths, key=len, reverse=True):
                if os.path.isdir(path):
                    lines.append(f'if exist "{path}" rmdir /s /q "{path}"')
                else:
                    lines.append(f'if exist "{path}" del /f /q "{path}"')
            lines.append("exit /b 0")
            with open(script_path, "w", encoding="utf-8", newline="\r\n") as handle:
                handle.write("\r\n".join(lines) + "\r\n")
            subprocess.Popen(
                ["cmd", "/c", script_path],
                close_fds=True,
                creationflags=(
                    int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
                    | int(getattr(subprocess, "DETACHED_PROCESS", 0))
                    | int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
                ),
            )
            return True

        script_path = os.path.join(tempfile.gettempdir(), f"{APP_ID}_self_destruct.sh")
        lines = ["#!/usr/bin/env sh", "sleep 2"]
        for path in sorted(delete_paths, key=len, reverse=True):
            escaped_path = path.replace("'", "'\"'\"'")
            lines.append("rm -rf '" + escaped_path + "'")
        with open(script_path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        os.chmod(script_path, 0o700)
        subprocess.Popen(["sh", script_path], close_fds=True, start_new_session=True)
        return True
    except Exception as exc:
        logger.warning("Self-destruct cleanup script could not be launched: %s", exc)
        return False


def run_self_destruct_flow(parent=None, on_complete=None):
    host = parent if parent is not None else root
    targets = _collect_self_destruct_targets()
    if not targets:
        notify("No game files were found for self-destruct.")
        return False

    try:
        first_confirm = ask_themed_yes_no(
            "Self-Destruct",
            "This will permanently delete all Kuki Klikker progress data.\n\nContinue to detailed confirmation?",
            parent=host,
            yes_text="Continue",
            no_text="Cancel",
            icon="🧨",
            accent="#ef4444",
        )
    except Exception:
        first_confirm = False
    if not first_confirm:
        return False

    if not _open_self_destruct_confirm_dialog(host, targets):
        return False

    notify("Self-destruct started. Deleting selected files...")

    def worker():
        deleted = []
        missing = []
        failed = []
        deferred = []

        for item in targets:
            raw_path = str(item.get("path", "")).strip()
            if not raw_path:
                continue
            abs_path = os.path.abspath(raw_path)
            if not _self_destruct_path_allowed(abs_path):
                failed.append((abs_path, "path is outside allowed game locations"))
                continue
            if bool(item.get("delete_after_exit", False)):
                deferred.append(abs_path)
                continue
            if not os.path.exists(abs_path):
                missing.append(abs_path)
                continue
            try:
                if os.path.isdir(abs_path) and not os.path.islink(abs_path):
                    shutil.rmtree(abs_path)
                else:
                    os.remove(abs_path)
                deleted.append(abs_path)
            except Exception as exc:
                failed.append((abs_path, str(exc)))

        def finish():
            if callable(on_complete):
                try:
                    on_complete()
                except Exception:
                    pass

            summary = (
                f"Self-destruct complete. Deleted: {len(deleted)}, "
                f"missing: {len(missing)}, failed: {len(failed)}."
            )
            if failed:
                logger.warning("Self-destruct had failures: %s", failed)
            if deferred:
                if _launch_self_destruct_cleanup_script(deferred):
                    notify(summary + " Closing game to remove executable files.")
                    try:
                        root.after(
                            800,
                            lambda: (
                                root.destroy(),
                                os._exit(0),
                            ),
                        )
                    except Exception:
                        try:
                            root.destroy()
                        except Exception:
                            pass
                    return
                notify(summary + " Some executable files require manual deletion after close.")
                return
            notify(summary + " Closing game now.")
            try:
                root.after(700, root.destroy)
            except Exception:
                try:
                    root.destroy()
                except Exception:
                    pass

        try:
            root.after(0, finish)
        except Exception:
            pass

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    return True


def open_event_window():
    """Dedicated event view so the main background stays visible."""
    global community_event_window, community_event_poll_job
    if community_event_window is not None:
        try:
            if community_event_window.winfo_exists():
                community_event_window.lift()
                community_event_window.focus_force()
                return
        except Exception:
            pass
        community_event_window = None

    event_window = tk.Toplevel(root)
    apply_standard_modal_shell(event_window)
    community_event_window = event_window
    event_window.title("Event")
    event_window.transient(root)
    event_window.minsize(640, 280)

    title_var = tk.StringVar(value="Community Event")
    subtitle_var = tk.StringVar(value="Loading event data...")
    progress_var = tk.StringVar(value="0.0%")
    footer_var = tk.StringVar(value=_friendly_online_refresh_text())
    poll_job = {"id": None}
    last_signature = {"value": None}

    card = tk.Frame(event_window, bg="#1e1b4b", relief=tk.FLAT, borderwidth=0, highlightthickness=1, highlightbackground="#4338ca")
    card.pack(fill=tk.BOTH, expand=True, padx=12, pady=(12, 10))

    header = tk.Frame(card, bg="#1e1b4b")
    header.pack(fill=tk.X, padx=12, pady=(10, 4))
    title_label = tk.Label(
        header,
        textvariable=title_var,
        font=("Segoe UI", 14, "bold"),
        fg="#e0e7ff",
        bg="#1e1b4b",
        anchor="w",
    )
    title_label.pack(anchor="w")

    subtitle_label = tk.Label(
        card,
        textvariable=subtitle_var,
        font=("Segoe UI", 10),
        fg="#c7d2fe",
        bg="#1e1b4b",
        justify=tk.LEFT,
        anchor="w",
    )
    subtitle_label.pack(fill=tk.X, padx=12, pady=(0, 10))

    progress_row = tk.Frame(card, bg="#1e1b4b")
    progress_row.pack(fill=tk.X, padx=12, pady=(0, 8))
    progress_canvas = tk.Canvas(
        progress_row,
        height=20,
        bg="#111827",
        highlightthickness=1,
        highlightbackground="#4f46e5",
        borderwidth=0,
    )
    progress_canvas.pack(side=tk.LEFT, fill=tk.X, expand=True)
    progress_fill = {"id": progress_canvas.create_rectangle(1, 1, 1, 19, fill="#6366f1", outline="")}
    progress_label = tk.Label(
        progress_row,
        textvariable=progress_var,
        font=("Segoe UI", 10, "bold"),
        fg="#e0e7ff",
        bg="#1e1b4b",
        width=8,
        anchor="e",
    )
    progress_label.pack(side=tk.LEFT, padx=(10, 0))

    footer_label = tk.Label(
        card,
        textvariable=footer_var,
        font=("Segoe UI", 9),
        fg="#a5b4fc",
        bg="#1e1b4b",
        justify=tk.LEFT,
        anchor="w",
        wraplength=580,
    )
    footer_label.pack(fill=tk.X, padx=12, pady=(2, 10))

    buttons_row = tk.Frame(event_window)
    buttons_row.pack(fill=tk.X, padx=12, pady=(0, 12))

    def render_event():
        if community_event_window is None:
            return
        try:
            if not community_event_window.winfo_exists():
                return
        except Exception:
            return

        snapshot = get_community_goal_snapshot()
        time_left_sec = _non_negative_int(snapshot.get("time_left_sec", 0), default=0)
        time_left_text = _format_duration_compact(time_left_sec)
        live_count = int(estimate_playfab_live_player_count(playfab_cached_updated_by_player, now_ts=time.time()))
        view = build_event_window_view(
            snapshot,
            event_name=PLAYFAB_PRESTIGE_MARATHON_EVENT_NAME,
            time_left_text=time_left_text,
            refresh_text=_friendly_online_refresh_text(),
            live_count=live_count,
            format_cookies=format_cookies,
        )
        title_text = str(view.get("title_text", ""))
        subtitle_text = str(view.get("subtitle_text", ""))
        footer_text = str(view.get("footer_text", ""))
        percent_text = str(view.get("percent_text", "0.0%"))
        progress = max(0.0, min(1.0, float(view.get("progress", 0.0))))
        card_bg = str(view.get("card_bg", "#1e1b4b"))
        border_color = str(view.get("border_color", "#4338ca"))
        title_fg = str(view.get("title_fg", "#e0e7ff"))
        subtitle_fg = str(view.get("subtitle_fg", "#c7d2fe"))
        footer_fg = str(view.get("footer_fg", "#a5b4fc"))
        track_bg = str(view.get("track_bg", "#111827"))
        track_border = str(view.get("track_border", "#4f46e5"))
        fill_color = str(view.get("fill_color", "#6366f1"))

        signature = (
            title_text,
            subtitle_text,
            percent_text,
            round(progress, 5),
            card_bg,
            border_color,
            fill_color,
            footer_text,
        )
        if signature == last_signature["value"]:
            return
        last_signature["value"] = signature

        title_var.set(title_text)
        subtitle_var.set(subtitle_text)
        progress_var.set(percent_text)
        footer_var.set(footer_text)

        for widget in (card, header, title_label, subtitle_label, progress_row, progress_label, footer_label):
            try:
                widget.config(bg=card_bg)
            except Exception:
                pass
        try:
            card.config(highlightbackground=border_color)
        except Exception:
            pass
        try:
            title_label.config(fg=title_fg)
            subtitle_label.config(fg=subtitle_fg)
            progress_label.config(fg=title_fg)
            footer_label.config(fg=footer_fg)
        except Exception:
            pass
        try:
            progress_canvas.update_idletasks()
            width = max(2, int(progress_canvas.winfo_width()))
            height = max(2, int(progress_canvas.winfo_height()))
            fill_w = max(1, int((width - 2) * progress))
            progress_canvas.config(bg=track_bg, highlightbackground=track_border)
            progress_canvas.coords(progress_fill["id"], 1, 1, 1 + fill_w, height - 1)
            progress_canvas.itemconfig(progress_fill["id"], fill=fill_color, outline="")
        except Exception:
            pass

    def schedule_poll():
        if community_event_window is None:
            return
        try:
            if not community_event_window.winfo_exists():
                return
        except Exception:
            return
        render_event()
        try:
            poll_job["id"] = community_event_window.after(1200, schedule_poll)
        except Exception:
            poll_job["id"] = None

    def sync_now():
        footer_var.set("Refreshing event data...")
        start_playfab_sync(force_submit=True, reschedule=False)
        render_event()

    def close_window():
        global community_event_window, community_event_poll_job
        if poll_job["id"] is not None and community_event_window is not None:
            try:
                community_event_window.after_cancel(poll_job["id"])
            except Exception:
                pass
        poll_job["id"] = None
        community_event_poll_job = None
        if community_event_window is not None:
            try:
                community_event_window.destroy()
            except Exception:
                pass
        community_event_window = None

    sync_btn = tk.Button(buttons_row, text="Refresh", width=UI_BUTTON_WIDTH_STANDARD, command=sync_now, bg="#dbeafe")
    sync_btn.pack(side=tk.LEFT, padx=(0, 6))
    board_btn = tk.Button(buttons_row, text="Leaderboard", width=UI_BUTTON_WIDTH_STANDARD, command=open_playfab_leaderboard, bg="#ede9fe")
    board_btn.pack(side=tk.LEFT, padx=(0, 6))
    close_btn = tk.Button(buttons_row, text="Close", width=UI_BUTTON_WIDTH_STANDARD, command=close_window, bg="#eeeeee")
    close_btn.pack(side=tk.RIGHT)
    for btn in (sync_btn, board_btn, close_btn):
        style_action_button(btn, normal_bg=str(btn.cget("bg")), hover_bg=_blend_color(str(btn.cget("bg")), "#93c5fd", 0.25))

    community_event_poll_job = poll_job
    render_event()
    schedule_poll()
    event_window.protocol("WM_DELETE_WINDOW", close_window)
    # Explicit policy for this modal: no Enter default action to avoid accidental refreshes.
    event_window.bind("<Return>", lambda _event: "break", add="+")
    event_window.bind("<KP_Enter>", lambda _event: "break", add="+")
    _bind_modal_shortcuts(event_window, close_action=close_window, focus_widget=sync_btn)
    auto_fit_toplevel_to_content(event_window, min_width=680, min_height=300)


def open_playfab_leaderboard():
    """Read-only global leaderboard view powered by background sync."""
    leaderboard_window = tk.Toplevel(root)
    apply_standard_modal_shell(leaderboard_window)
    leaderboard_window.title("Global Leaderboard")
    leaderboard_window.transient(root)
    leaderboard_window.minsize(980, 560)

    status_var = tk.StringVar(value="Connecting to leaderboard...")
    last_success_var = tk.StringVar(value="Last update: -")
    next_sync_var = tk.StringVar(value="Next refresh: soon.")
    live_players_var = tk.StringVar(value="Players online now: estimating...")
    my_rank_var = tk.StringVar(value="Your rank: -")
    goal_var = tk.StringVar(value="")
    summary_var = tk.StringVar(value="Loading players...")
    display_name_var = tk.StringVar(value=str(playfab_display_name or ""))
    selection_var = tk.StringVar(value="Selected player: none")
    poll_job = None
    last_render_signature = {"value": None}
    health_pill_var = tk.StringVar(value="WAITING")
    sort_state = {"column": "rank", "descending": False}
    heading_labels = {
        "rank": "#",
        "player": "Player",
        "title": "Title",
        "score": "Cookies",
        "cps": "CPS",
        "level": "Level",
        "prestige": "Resets",
        "achievements": "Achv",
        "playtime": "Playtime",
        "updated": "Last Updated",
    }

    header = tk.Frame(leaderboard_window, bg="white", relief=tk.GROOVE, borderwidth=1)
    header.pack(fill=tk.X, padx=12, pady=(12, 8))
    header_row = tk.Frame(header, bg="white")
    header_row.pack(fill=tk.X, padx=10, pady=(8, 2))
    tk.Label(
        header_row,
        text="Global Leaderboard",
        font=("Segoe UI", 12, "bold"),
        bg="white",
        fg=UI_TEXT_PRIMARY,
    ).pack(side=tk.LEFT)
    health_pill = tk.Label(
        header_row,
        textvariable=health_pill_var,
        font=("Segoe UI", 9, "bold"),
        bg="#fef3c7",
        fg="#92400e",
        padx=10,
        pady=3,
    )
    health_pill.pack(side=tk.RIGHT)
    tk.Label(
        header,
        text="This board refreshes automatically while you play.",
        font=("Segoe UI", 9),
        bg="white",
        fg=UI_TEXT_MUTED,
        justify=tk.LEFT,
    ).pack(anchor="w", padx=10, pady=(0, 8))

    status_row = tk.Frame(leaderboard_window, bg=leaderboard_window.cget("bg"), borderwidth=0, highlightthickness=0)
    status_row.pack(fill=tk.X, padx=14, pady=(0, 2))
    status_icon_label = tk.Label(status_row, bg=status_row.cget("bg"), borderwidth=0, highlightthickness=0)
    status_icon_label.pack(side=tk.LEFT, padx=(0, 6))
    _set_status_icon_label(status_icon_label, "sync_stale", bg=status_row.cget("bg"))
    status_label = tk.Label(
        status_row,
        textvariable=status_var,
        font=("Segoe UI", 9),
        fg=UI_TEXT_MUTED,
        bg=status_row.cget("bg"),
        anchor="w",
        justify=tk.LEFT,
    )
    status_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

    last_success_row = tk.Frame(leaderboard_window, bg=leaderboard_window.cget("bg"), borderwidth=0, highlightthickness=0)
    last_success_row.pack(fill=tk.X, padx=14, pady=(0, 2))
    last_success_icon_label = tk.Label(last_success_row, bg=last_success_row.cget("bg"), borderwidth=0, highlightthickness=0)
    last_success_icon_label.pack(side=tk.LEFT, padx=(0, 6))
    _set_status_icon_label(last_success_icon_label, "clock", bg=last_success_row.cget("bg"))
    last_success_label = tk.Label(
        last_success_row,
        textvariable=last_success_var,
        font=("Segoe UI", 9),
        fg=UI_TEXT_MUTED,
        bg=last_success_row.cget("bg"),
        anchor="w",
        justify=tk.LEFT,
    )
    last_success_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

    next_sync_row = tk.Frame(leaderboard_window, bg=leaderboard_window.cget("bg"), borderwidth=0, highlightthickness=0)
    next_sync_row.pack(fill=tk.X, padx=14, pady=(0, 4))
    next_sync_icon_label = tk.Label(next_sync_row, bg=next_sync_row.cget("bg"), borderwidth=0, highlightthickness=0)
    next_sync_icon_label.pack(side=tk.LEFT, padx=(0, 6))
    _set_status_icon_label(next_sync_icon_label, "next", bg=next_sync_row.cget("bg"))
    next_sync_label = tk.Label(
        next_sync_row,
        textvariable=next_sync_var,
        font=("Segoe UI", 9),
        fg=UI_TEXT_MUTED,
        bg=next_sync_row.cget("bg"),
        anchor="w",
        justify=tk.LEFT,
    )
    next_sync_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

    live_players_row = tk.Frame(leaderboard_window, bg=leaderboard_window.cget("bg"), borderwidth=0, highlightthickness=0)
    live_players_row.pack(fill=tk.X, padx=14, pady=(0, 4))
    live_players_icon_label = tk.Label(live_players_row, bg=live_players_row.cget("bg"), borderwidth=0, highlightthickness=0)
    live_players_icon_label.pack(side=tk.LEFT, padx=(0, 6))
    _set_status_icon_label(live_players_icon_label, "players", bg=live_players_row.cget("bg"))
    live_players_label = tk.Label(
        live_players_row,
        textvariable=live_players_var,
        font=("Segoe UI", 9, "bold"),
        fg="#166534",
        bg=live_players_row.cget("bg"),
        anchor="w",
        justify=tk.LEFT,
    )
    live_players_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

    my_rank_row = tk.Frame(leaderboard_window, bg=leaderboard_window.cget("bg"), borderwidth=0, highlightthickness=0)
    my_rank_row.pack(fill=tk.X, padx=14, pady=(0, 6))
    my_rank_icon_label = tk.Label(my_rank_row, bg=my_rank_row.cget("bg"), borderwidth=0, highlightthickness=0)
    my_rank_icon_label.pack(side=tk.LEFT, padx=(0, 6))
    _set_status_icon_label(my_rank_icon_label, "rank", bg=my_rank_row.cget("bg"))
    my_rank_label = tk.Label(
        my_rank_row,
        textvariable=my_rank_var,
        font=("Segoe UI", 9, "bold"),
        fg=UI_ACCENT,
        bg=my_rank_row.cget("bg"),
        anchor="w",
        justify=tk.LEFT,
    )
    my_rank_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

    goal_label = tk.Label(
        leaderboard_window,
        textvariable=goal_var,
        font=("Segoe UI", 9, "bold"),
        fg="#7c3aed",
        anchor="w",
        justify=tk.LEFT,
    )
    goal_label.pack(fill=tk.X, padx=14, pady=(0, 6))

    controls_card = tk.Frame(leaderboard_window, bg="white", relief=tk.GROOVE, borderwidth=1)
    controls_card.pack(fill=tk.X, padx=12, pady=(0, 8))
    tk.Label(
        controls_card,
        text="All Players",
        font=("Segoe UI", 9, "bold"),
        bg="white",
        fg=UI_TEXT_MUTED,
        anchor="w",
        justify=tk.LEFT,
    ).pack(fill=tk.X, padx=10, pady=(8, 2))

    summary_row = tk.Frame(controls_card, bg="white", borderwidth=0, highlightthickness=0)
    summary_row.pack(fill=tk.X, padx=10, pady=(0, 8))
    summary_icon_label = tk.Label(summary_row, bg="white", borderwidth=0, highlightthickness=0)
    summary_icon_label.pack(side=tk.LEFT, padx=(0, 6))
    _set_status_icon_label(summary_icon_label, "summary", bg="white")
    summary_label = tk.Label(
        summary_row,
        textvariable=summary_var,
        font=("Segoe UI", 9),
        bg="white",
        fg=UI_TEXT_MUTED,
        anchor="w",
        justify=tk.LEFT,
    )
    summary_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

    list_card = tk.Frame(leaderboard_window, bg="white", relief=tk.GROOVE, borderwidth=1)
    list_card.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 10))

    tree_columns = (
        "rank",
        "player",
        "title",
        "score",
        "cps",
        "level",
        "prestige",
        "achievements",
        "playtime",
        "updated",
    )
    leaderboard_tree = ttk.Treeview(list_card, columns=tree_columns, show="headings", height=14)
    for col_key, col_title in heading_labels.items():
        leaderboard_tree.heading(col_key, text=col_title)
    leaderboard_tree.column("rank", width=55, anchor="center", stretch=False)
    leaderboard_tree.column("player", width=180, anchor="w")
    leaderboard_tree.column("title", width=130, anchor="center", stretch=False)
    leaderboard_tree.column("score", width=135, anchor="e")
    leaderboard_tree.column("cps", width=100, anchor="e")
    leaderboard_tree.column("level", width=60, anchor="center")
    leaderboard_tree.column("prestige", width=70, anchor="center")
    leaderboard_tree.column("achievements", width=82, anchor="center")
    leaderboard_tree.column("playtime", width=105, anchor="center")
    leaderboard_tree.column("updated", width=132, anchor="center")
    leaderboard_tree.tag_configure("row_even", background="#f8fafc")
    leaderboard_tree.tag_configure("row_odd", background="#ffffff")
    leaderboard_tree.tag_configure("me", background="#dbeafe", foreground="#15803d", font=("Segoe UI", 9, "bold"))
    leaderboard_tree.tag_configure("empty", foreground="#64748b")

    tree_scrollbar = ttk.Scrollbar(list_card, orient="vertical", command=leaderboard_tree.yview)
    leaderboard_tree.configure(yscrollcommand=tree_scrollbar.set)
    leaderboard_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), pady=8)
    tree_scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 8), pady=8)

    buttons_row = tk.Frame(leaderboard_window)
    buttons_row.pack(fill=tk.X, padx=12, pady=(0, 12))
    row_player_by_item = {}
    row_name_by_item = {}
    row_score_by_item = {}

    def window_alive():
        try:
            return leaderboard_window.winfo_exists()
        except Exception:
            return False

    def _coerce_int(value):
        try:
            return int(value)
        except Exception:
            return None

    achievement_total_tracked = max(0, int(get_tracked_achievement_counts([]).get("total", 0)))

    def _apply_reconstructed_score_ranks(rows):
        if not isinstance(rows, list) or not rows:
            return rows
        ordered_rows = sorted(
            rows,
            key=lambda row: (
                -int(row.get("score", 0)),
                int(row.get("server_rank", row.get("rank", 0))),
                str(row.get("player_id", "")),
            ),
        )
        for idx, row in enumerate(ordered_rows, start=1):
            row["rank"] = int(idx)
        return rows

    def build_rows(
        entries,
        score_hi_map=None,
        score_lo_map=None,
        cps_map=None,
        level_map=None,
        prestige_map=None,
        achievements_map=None,
        playtime_map=None,
        updated_map=None,
    ):
        score_hi_map = score_hi_map or {}
        score_lo_map = score_lo_map or {}
        cps_map = cps_map or {}
        level_map = level_map or {}
        prestige_map = prestige_map or {}
        achievements_map = achievements_map or {}
        playtime_map = playtime_map or {}
        updated_map = updated_map or {}
        rows = []
        my_id = str(playfab_player_id or "").strip()

        for entry in entries:
            server_rank = int(entry.get("Position", 0)) + 1
            player_id = str(entry.get("PlayFabId") or "").strip()
            display = str(entry.get("DisplayName") or "").strip()
            if not display:
                display = f"Player {player_id[:8]}" if player_id else "Anonymous"
            is_me = bool(player_id) and player_id == my_id
            if is_me and "(You)" not in display:
                display = f"{display} (You)"

            score = _resolve_playfab_entry_score(
                entry,
                score_hi_map=score_hi_map,
                score_lo_map=score_lo_map,
            )
            cps_value = _coerce_int(cps_map.get(player_id, None))
            level_value = _coerce_int(level_map.get(player_id, None))
            prestige_value = _coerce_int(prestige_map.get(player_id, None))
            achievements_value = _coerce_int(achievements_map.get(player_id, None))
            playtime_value = _coerce_int(playtime_map.get(player_id, None))
            updated_value = _coerce_int(updated_map.get(player_id, None))

            title_parts = []
            if (
                bool(playfab_first_billion_state.get("achieved", False))
                and str(playfab_first_billion_state.get("player_id", "")) == player_id
            ):
                title_parts.append(PLAYFAB_FIRST_BILLION_TITLE)
            if (
                achievement_total_tracked > 0
                and achievements_value is not None
                and int(achievements_value) >= int(achievement_total_tracked)
            ):
                title_parts.append(PLAYFAB_ACHIEVEMENT_MASTER_TITLE)
            player_title = " | ".join(title_parts) if title_parts else "-"

            rows.append(
                {
                    "rank": server_rank,
                    "server_rank": server_rank,
                    "player_id": player_id,
                    "player": display,
                    "title": player_title,
                    "score": score,
                    "cps": cps_value,
                    "level": level_value,
                    "prestige": prestige_value,
                    "achievements": (max(0, int(achievements_value)) if achievements_value is not None else None),
                    "playtime": playtime_value,
                    "updated": updated_value,
                    "is_me": is_me,
                }
            )

        _apply_reconstructed_score_ranks(rows)
        return rows

    def sort_rows(rows):
        column = str(sort_state.get("column", "rank"))
        descending = bool(sort_state.get("descending", False))

        def key_fn(row):
            if column == "rank":
                return int(row.get("rank", 0))
            if column == "player":
                return str(row.get("player", "")).lower()
            if column == "title":
                return str(row.get("title", "")).lower()
            if column == "score":
                return int(row.get("score", 0))
            if column == "cps":
                return int(row.get("cps", -1) if row.get("cps", None) is not None else -1)
            if column == "level":
                return int(row.get("level", -1) if row.get("level", None) is not None else -1)
            if column == "prestige":
                return int(row.get("prestige", -1) if row.get("prestige", None) is not None else -1)
            if column == "achievements":
                return int(row.get("achievements", -1) if row.get("achievements", None) is not None else -1)
            if column == "playtime":
                return int(row.get("playtime", -1) if row.get("playtime", None) is not None else -1)
            if column == "updated":
                return int(row.get("updated", 0) if row.get("updated", None) is not None else 0)
            return 0

        return sorted(rows, key=key_fn, reverse=descending)

    def populate_rows(rows):
        if not window_alive():
            return
        row_player_by_item.clear()
        row_name_by_item.clear()
        row_score_by_item.clear()
        for item in leaderboard_tree.get_children():
            leaderboard_tree.delete(item)

        if not rows:
            leaderboard_tree.insert(
                "",
                tk.END,
                values=("-", "No leaderboard entries yet.", "-", "-", "-", "-", "-", "-", "-", "-"),
                tags=("empty",),
            )
            _refresh_selection_ui()
            return

        for idx, row in enumerate(rows):
            base_tag = "row_even" if (idx % 2) == 0 else "row_odd"
            tags = [base_tag]
            if bool(row.get("is_me", False)):
                tags.append("me")
            item_id = leaderboard_tree.insert(
                "",
                tk.END,
                values=(
                    row.get("rank", "-"),
                    row.get("player", "-"),
                    row.get("title", "-"),
                    format_cookies(int(row.get("score", 0))),
                    format_cookies(int(row["cps"])) if row.get("cps", None) is not None else "-",
                    str(row["level"]) if row.get("level", None) is not None else "-",
                    str(row["prestige"]) if row.get("prestige", None) is not None else "-",
                    (
                        (
                            f"{int(row['achievements'])}/{int(achievement_total_tracked)}"
                            if achievement_total_tracked > 0
                            else str(int(row["achievements"]))
                        )
                        if row.get("achievements", None) is not None
                        else "-"
                    ),
                    _format_duration_compact(int(row["playtime"])) if row.get("playtime", None) is not None else "-",
                    format_unix_timestamp(row.get("updated", None)),
                ),
                tags=tuple(tags),
            )
            row_player_by_item[item_id] = str(row.get("player_id", "")).strip()
            row_name_by_item[item_id] = str(row.get("player", "")).replace(" (You)", "").strip()
            try:
                row_score_by_item[item_id] = int(row.get("score", 0))
            except Exception:
                row_score_by_item[item_id] = 0
        _refresh_selection_ui()

    def update_headings():
        for col_key, base_title in heading_labels.items():
            title = base_title
            if str(sort_state.get("column")) == col_key:
                title = f"{base_title} {'▼' if bool(sort_state.get('descending', False)) else '▲'}"
            leaderboard_tree.heading(col_key, text=title, command=lambda key=col_key: on_sort_column(key))

    def on_sort_column(column_key):
        if str(sort_state.get("column")) == str(column_key):
            sort_state["descending"] = not bool(sort_state.get("descending", False))
        else:
            sort_state["column"] = str(column_key)
            sort_state["descending"] = str(column_key) in {
                "score",
                "cps",
                "level",
                "prestige",
                "achievements",
                "playtime",
                "updated",
            }
        update_headings()
        render_from_cache(force=True)

    def update_summary(rows):
        source_count = len(rows)
        top_score = max((int(row.get("score", 0)) for row in rows), default=0)

        my_score = 0
        if isinstance(playfab_cached_me_entry, dict):
            my_score = _resolve_playfab_entry_score(
                playfab_cached_me_entry,
                score_hi_map=playfab_cached_score_hi_by_player,
                score_lo_map=playfab_cached_score_lo_by_player,
            )
        gap = max(0, top_score - my_score)
        live_count = estimate_playfab_live_player_count(playfab_cached_updated_by_player, now_ts=time.time())
        summary_var.set(
            f"Showing {source_count} players. Top: {format_cookies(top_score)} cookies. "
            f"Online: {live_count}. Need {format_cookies(gap)} cookies for #1."
        )

    def refresh_live_counter():
        if not window_alive():
            return
        live_count = estimate_playfab_live_player_count(playfab_cached_updated_by_player, now_ts=time.time())
        live_players_var.set(f"Players online now: {live_count} (estimate)")

    def refresh_sync_health():
        if not window_alive():
            return None
        model = derive_sync_health(
            sync_in_progress=bool(playfab_sync_in_progress),
            last_sync_error=str(playfab_last_sync_error),
            last_sync_status=str(playfab_last_sync_status),
            last_success_sync_ts=float(playfab_last_success_sync_ts),
            last_leaderboard_sync_ts=float(playfab_last_leaderboard_sync_ts),
            next_sync_due_ts=float(playfab_next_sync_due_ts),
            auto_sync_interval_ms=int(PLAYFAB_AUTO_SYNC_INTERVAL_MS),
            now=time.time(),
        )
        state_color = {
            "SYNCING": "#1d4ed8",
            "ERROR": "#b91c1c",
            "STALE": "#92400e",
            "LIVE": "#166534",
        }.get(str(model.state), UI_TEXT_MUTED)
        state_icon_key = {
            "SYNCING": "sync_syncing",
            "ERROR": "sync_error",
            "STALE": "sync_stale",
            "LIVE": "sync_live",
        }.get(str(model.state), "sync_stale")

        health_pill_var.set(model.pill_text)
        health_pill.config(bg=model.pill_bg, fg=model.pill_fg)
        status_var.set(str(model.status_text))
        last_success_var.set(str(model.last_success_text))
        next_sync_var.set(str(model.next_sync_text))
        _set_status_icon_label(status_icon_label, state_icon_key, bg=status_row.cget("bg"))
        try:
            status_label.config(fg=state_color)
            last_success_label.config(fg=UI_TEXT_MUTED)
            next_sync_label.config(fg=UI_TEXT_MUTED)
        except Exception:
            pass
        refresh_live_counter()
        return model

    def render_from_cache(force=False):
        if not window_alive():
            return
        signature = (
            float(playfab_last_leaderboard_sync_ts),
            len(playfab_cached_leaderboard_entries),
            len(playfab_cached_around_entries),
            str(playfab_cached_me_entry),
            str(playfab_first_billion_state),
            len(playfab_cached_score_hi_by_player),
            len(playfab_cached_score_lo_by_player),
            len(playfab_cached_cps_by_player),
            len(playfab_cached_level_by_player),
            len(playfab_cached_prestige_by_player),
            len(playfab_cached_achievements_by_player),
            len(playfab_cached_playtime_by_player),
            len(playfab_cached_updated_by_player),
            str(sort_state.get("column", "rank")),
            bool(sort_state.get("descending", False)),
        )
        if not force and signature == last_render_signature["value"]:
            return
        last_render_signature["value"] = signature

        rows = build_rows(
            playfab_cached_leaderboard_entries,
            score_hi_map=playfab_cached_score_hi_by_player,
            score_lo_map=playfab_cached_score_lo_by_player,
            cps_map=playfab_cached_cps_by_player,
            level_map=playfab_cached_level_by_player,
            prestige_map=playfab_cached_prestige_by_player,
            achievements_map=playfab_cached_achievements_by_player,
            playtime_map=playfab_cached_playtime_by_player,
            updated_map=playfab_cached_updated_by_player,
        )
        ranks_by_player = {
            str(row.get("player_id", "")).strip(): int(row.get("rank", 0))
            for row in rows
            if str(row.get("player_id", "")).strip()
        }

        me = playfab_cached_me_entry if isinstance(playfab_cached_me_entry, dict) else None
        if me is not None:
            rank = int(me.get("Position", 0)) + 1
            score = _resolve_playfab_entry_score(
                me,
                score_hi_map=playfab_cached_score_hi_by_player,
                score_lo_map=playfab_cached_score_lo_by_player,
            )
            me_id = str(me.get("PlayFabId") or "").strip()
            if me_id and me_id in ranks_by_player:
                rank = int(ranks_by_player.get(me_id, rank))
            title_suffix = ""
            if (
                bool(playfab_first_billion_state.get("achieved", False))
                and str(playfab_first_billion_state.get("player_id", "")) == me_id
            ):
                title_suffix = f" | Title: {PLAYFAB_FIRST_BILLION_TITLE}"
            my_rank_var.set(f"Your rank: #{rank} | Cookies: {format_cookies(score)}{title_suffix}")
            if not str(display_name_var.get()).strip():
                cached_name = str(me.get("DisplayName") or "").strip()
                if cached_name:
                    display_name_var.set(cached_name)
        else:
            my_rank_var.set("Your rank: updating...")

        if bool(playfab_first_billion_state.get("achieved", False)):
            winner_name = str(playfab_first_billion_state.get("display_name", "")).strip() or "Unknown"
            goal_var.set(
                f"Community Goal: {winner_name} earned '{PLAYFAB_FIRST_BILLION_TITLE}' "
                f"for reaching {format_cookies(PLAYFAB_FIRST_BILLION_TARGET)} cookies first."
            )
        else:
            top_score = 0
            if rows:
                top_score = max((int(row.get("score", 0)) for row in rows), default=0)
            remaining = max(0, PLAYFAB_FIRST_BILLION_TARGET - top_score)
            goal_var.set(
                f"Community Goal: First to {format_cookies(PLAYFAB_FIRST_BILLION_TARGET)} cookies "
                f"wins '{PLAYFAB_FIRST_BILLION_TITLE}'. Remaining from top: {format_cookies(remaining)}. "
                f"Keep climbing!"
            )

        sorted_rows = sort_rows(rows)
        update_summary(rows)
        populate_rows(sorted_rows)

    def schedule_poll():
        nonlocal poll_job
        if not window_alive():
            return
        model = refresh_sync_health()
        try:
            retry_btn.config(state=("normal" if model is not None and model.can_retry else "disabled"))
        except Exception:
            pass
        render_from_cache(force=False)
        try:
            next_delay_ms = 500 if bool(playfab_sync_in_progress) else 900
            poll_job = leaderboard_window.after(next_delay_ms, schedule_poll)
        except Exception:
            poll_job = None

    def close_window():
        nonlocal poll_job
        if poll_job is not None:
            try:
                leaderboard_window.after_cancel(poll_job)
            except Exception:
                pass
            poll_job = None
        leaderboard_window.destroy()

    def retry_now():
        if playfab_sync_in_progress:
            return
        status_var.set("Refreshing leaderboard...")
        start_playfab_sync(force_submit=True, reschedule=False)

    def update_name_now(event=None):
        raw_name = str(display_name_var.get() or "")
        cleaned_name = _sanitize_playfab_display_name(raw_name)
        if not cleaned_name:
            status_var.set("Name update failed: use 3-25 visible characters.")
            notify("Leaderboard name update failed: use 3-25 visible characters.")
            return "break"

        try:
            rename_btn.config(state="disabled")
        except Exception:
            pass
        status_var.set("Updating leaderboard display name...")

        def task():
            return playfab_update_display_name(cleaned_name)

        def on_success(updated_name):
            global playfab_last_sync_status
            _update_playfab_cached_display_name(updated_name)
            display_name_var.set(updated_name)
            playfab_last_sync_status = f"Leaderboard name updated to '{updated_name}'."
            status_var.set(playfab_last_sync_status)
            notify(f"Leaderboard name updated: {updated_name}")
            schedule_save(700)
            try:
                rename_btn.config(state="normal")
            except Exception:
                pass
            start_playfab_sync(force_submit=True, reschedule=False)

        def on_error(exc):
            message = _format_playfab_exception(exc)
            status_var.set(f"Name update failed: {message}")
            notify(f"Leaderboard name update failed: {message}")
            try:
                rename_btn.config(state="normal")
            except Exception:
                pass

        _run_async_task(task, on_success=on_success, on_error=on_error)
        return "break"

    def _selected_player_context():
        selection = leaderboard_tree.selection()
        if not selection:
            return None
        item_id = str(selection[0])
        player_id = str(row_player_by_item.get(item_id, "")).strip()
        if not player_id:
            return None
        display_name = str(row_name_by_item.get(item_id, "")).strip() or f"Player {player_id[:8]}"
        try:
            score_value = int(row_score_by_item.get(item_id, 0))
        except Exception:
            score_value = 0
        return {
            "player_id": player_id,
            "display_name": display_name,
            "score": max(0, score_value),
        }

    def _refresh_selection_ui():
        context = _selected_player_context()
        if context is None:
            selection_var.set("Selected player: none")
            try:
                copy_id_btn.config(state="disabled")
            except Exception:
                pass
            return
        selection_var.set(
            f"Selected player: {context['display_name']} | {format_cookies(context['score'])} cookies"
        )
        try:
            copy_id_btn.config(state="normal")
        except Exception:
            pass

    def copy_selected_player_id():
        context = _selected_player_context()
        if context is None:
            notify("Select a leaderboard row first.")
            return
        try:
            root.clipboard_clear()
            root.clipboard_append(context["player_id"])
            notify(f"Copied player ID for {context['display_name']}.")
        except Exception:
            notify("Could not copy player ID to clipboard.")

    def admin_set_selected_winner():
        if not PLAYFAB_GOAL_ADMIN_TOOLS_ENABLED:
            notify("Admin tools are disabled.")
            return
        if not str(PLAYFAB_GOAL_ADMIN_FUNCTION or "").strip():
            notify("Admin override unavailable: set PLAYFAB_GOAL_ADMIN_FUNCTION first.")
            return
        context = _selected_player_context()
        if context is None:
            notify("Select a leaderboard row first.")
            return
        prompt = (
            f"Set winner to '{context['display_name']}' ({context['player_id'][:10]}...)?\n\n"
            "This is an authoritative community-goal override."
        )
        try:
            confirmed = ask_themed_yes_no(
                "Admin Override",
                prompt,
                parent=leaderboard_window,
                yes_text="Set Winner",
                no_text="Cancel",
                icon="👑",
                accent="#a855f7",
            )
        except Exception:
            confirmed = False
        if not confirmed:
            return

        status_var.set("Applying admin winner override...")

        def task():
            return playfab_goal_admin_set_winner(
                context["player_id"],
                display_name=context["display_name"],
                score=context["score"],
            )

        def on_success(new_state):
            global playfab_first_billion_state, playfab_first_billion_source
            global playfab_first_billion_last_error, playfab_first_billion_announced_id
            playfab_first_billion_state = dict(new_state)
            playfab_first_billion_source = "authoritative"
            playfab_first_billion_last_error = ""
            playfab_first_billion_announced_id = str(new_state.get("player_id", "")).strip()
            notify(f"👑 Admin override applied: {context['display_name']} is now the winner.")
            update_community_goal_banner()
            start_playfab_sync(force_submit=False, reschedule=False)

        def on_error(exc):
            message = _format_playfab_exception(exc)
            status_var.set(f"Admin override failed: {message}")
            notify(f"Admin override failed: {message}")

        _run_async_task(task, on_success=on_success, on_error=on_error)

    def admin_reset_event():
        if not PLAYFAB_GOAL_ADMIN_TOOLS_ENABLED:
            notify("Admin tools are disabled.")
            return
        if not str(PLAYFAB_GOAL_ADMIN_FUNCTION or "").strip():
            notify("Admin reset unavailable: set PLAYFAB_GOAL_ADMIN_FUNCTION first.")
            return
        try:
            confirmed = ask_themed_yes_no(
                "Reset Event",
                "Reset the first-to-1B community goal globally?\n\nThis affects all players.",
                parent=leaderboard_window,
                yes_text="Reset Event",
                no_text="Cancel",
                icon="♻️",
                accent="#0ea5e9",
            )
        except Exception:
            confirmed = False
        if not confirmed:
            return

        status_var.set("Resetting community goal...")

        def task():
            return playfab_goal_admin_reset()

        def on_success(new_state):
            global playfab_first_billion_state, playfab_first_billion_source
            global playfab_first_billion_last_error, playfab_first_billion_announced_id
            playfab_first_billion_state = dict(new_state)
            playfab_first_billion_source = "authoritative"
            playfab_first_billion_last_error = ""
            playfab_first_billion_announced_id = ""
            notify("♻️ Community goal reset completed.")
            update_community_goal_banner()
            start_playfab_sync(force_submit=False, reschedule=False)

        def on_error(exc):
            message = _format_playfab_exception(exc)
            status_var.set(f"Community goal reset failed: {message}")
            notify(f"Community goal reset failed: {message}")

        _run_async_task(task, on_success=on_success, on_error=on_error)

    retry_btn = tk.Button(buttons_row, text="Refresh", width=UI_BUTTON_WIDTH_STANDARD, command=retry_now, bg="#dbeafe")
    retry_btn.pack(side=tk.LEFT, padx=(0, 6))
    copy_id_btn = tk.Button(
        buttons_row,
        text="Copy Player ID",
        width=14,
        command=copy_selected_player_id,
        bg="#e2e8f0",
        state="disabled",
    )
    copy_id_btn.pack(side=tk.LEFT, padx=(0, 8))
    selection_label = tk.Label(
        buttons_row,
        textvariable=selection_var,
        fg=UI_TEXT_MUTED,
        font=("Segoe UI", 9),
        anchor="w",
        justify=tk.LEFT,
    )
    selection_label.pack(side=tk.LEFT, padx=(0, 8))
    tk.Label(buttons_row, text="Name:", fg=UI_TEXT_MUTED).pack(side=tk.LEFT, padx=(4, 4))
    name_entry = tk.Entry(buttons_row, width=22, textvariable=display_name_var)
    name_entry.pack(side=tk.LEFT, padx=(0, 6))
    name_entry.bind("<Return>", update_name_now)
    rename_btn = tk.Button(buttons_row, text="Update Name", width=UI_BUTTON_WIDTH_STANDARD, command=update_name_now, bg="#ede9fe")
    rename_btn.pack(side=tk.LEFT, padx=(0, 6))
    close_btn = tk.Button(buttons_row, text="Close", width=UI_BUTTON_WIDTH_STANDARD, command=close_window, bg="#eeeeee")
    close_btn.pack(side=tk.RIGHT)

    for btn in (retry_btn, copy_id_btn, rename_btn, close_btn):
        style_action_button(btn, normal_bg=str(btn.cget("bg")), hover_bg=_blend_color(str(btn.cget("bg")), "#93c5fd", 0.25))

    leaderboard_tree.bind("<<TreeviewSelect>>", lambda _event: _refresh_selection_ui())
    _bind_modal_shortcuts(leaderboard_window, close_action=close_window, focus_widget=leaderboard_tree)
    _refresh_selection_ui()
    update_headings()
    refresh_sync_health()
    render_from_cache(force=True)
    schedule_poll()
    start_playfab_sync(force_submit=True, reschedule=False)
    leaderboard_window.protocol("WM_DELETE_WINDOW", close_window)
    auto_fit_toplevel_to_content(leaderboard_window, min_width=980, min_height=600)


def open_settings():
    """Open settings window for common runtime options."""
    global effects_enabled, sfx_enabled

    settings_window = tk.Toplevel(root)
    apply_standard_modal_shell(settings_window)
    settings_window.title("Game Settings")
    settings_window.transient(root)
    settings_window.minsize(460, 420)
    settings_window.geometry("720x760")

    settings_host = tk.Frame(settings_window)
    settings_host.pack(fill=tk.BOTH, expand=True)

    settings_canvas = tk.Canvas(settings_host, highlightthickness=0, borderwidth=0)
    settings_scrollbar = ttk.Scrollbar(settings_host, orient=tk.VERTICAL, command=settings_canvas.yview)
    settings_canvas.configure(yscrollcommand=settings_scrollbar.set)
    settings_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    settings_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    settings_content = tk.Frame(settings_canvas)
    settings_canvas_window = settings_canvas.create_window((0, 0), window=settings_content, anchor="nw")
    settings_parent = settings_content

    def _sync_settings_scrollregion(_event=None):
        try:
            settings_canvas.configure(scrollregion=settings_canvas.bbox("all"))
        except Exception:
            pass

    def _sync_settings_content_width(event=None):
        if event is None:
            return
        try:
            settings_canvas.itemconfigure(settings_canvas_window, width=max(1, int(event.width)))
        except Exception:
            pass

    def _settings_mousewheel(event):
        steps = _mousewheel_steps_from_event(event)
        if steps != 0:
            settings_canvas.yview_scroll(steps, "units")
            return "break"
        return None

    def _settings_pointer_over_canvas():
        try:
            pointer_x = int(settings_window.winfo_pointerx())
            pointer_y = int(settings_window.winfo_pointery())
            left = int(settings_canvas.winfo_rootx())
            top = int(settings_canvas.winfo_rooty())
            right = left + max(1, int(settings_canvas.winfo_width()))
            bottom = top + max(1, int(settings_canvas.winfo_height()))
            return left <= pointer_x <= right and top <= pointer_y <= bottom
        except Exception:
            return False

    def _settings_mousewheel_scoped(event):
        if not _settings_pointer_over_canvas():
            return None
        return _settings_mousewheel(event)

    settings_content.bind("<Configure>", _sync_settings_scrollregion, add="+")
    settings_canvas.bind("<Configure>", _sync_settings_content_width, add="+")
    settings_window.bind("<MouseWheel>", _settings_mousewheel_scoped, add="+")
    settings_window.bind("<Button-4>", _settings_mousewheel_scoped, add="+")
    settings_window.bind("<Button-5>", _settings_mousewheel_scoped, add="+")

    title = tk.Label(settings_parent, text="Game Settings", font=("Segoe UI", 13, "bold"))
    title.pack(anchor="w", padx=12, pady=(12, 8))
    tk.Label(
        settings_parent,
        text="Audio, visuals, online sync, and account safety options.",
        font=("Segoe UI", 9),
        fg=UI_TEXT_MUTED,
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=12, pady=(0, 8))

    audio_card = tk.Frame(settings_parent, relief=tk.GROOVE, borderwidth=1, bg="white")
    audio_card.pack(fill=tk.X, padx=12, pady=(0, 8))
    tk.Label(audio_card, text="Sound", font=("Segoe UI", 10, "bold"), bg="white").pack(anchor="w", padx=10, pady=(8, 4))

    audio_row = tk.Frame(audio_card, bg="white")
    audio_row.pack(fill=tk.X, padx=10, pady=(0, 4))
    tk.Label(audio_row, text="Music Volume", bg="white").pack(side=tk.LEFT)
    volume_preview_var = tk.StringVar(value=f"{int(round(volume_percent))}%")
    tk.Label(audio_row, textvariable=volume_preview_var, bg="white", font=("Segoe UI", 9, "bold")).pack(side=tk.RIGHT)

    def on_settings_volume_change(value):
        change_volume(value)
        try:
            numeric = int(round(float(value)))
        except Exception:
            numeric = 0
        volume_preview_var.set(f"{numeric}%")
        if "volume_value_var" in globals() and volume_value_var is not None:
            try:
                volume_value_var.set(f"{numeric}%")
            except Exception:
                pass
        if "volume_slider" in globals() and volume_slider is not None:
            try:
                volume_slider.set(float(value))
            except Exception:
                pass
        schedule_save(900)

    settings_volume_slider = ttk.Scale(
        audio_card,
        from_=0,
        to=100,
        orient=tk.HORIZONTAL,
        command=on_settings_volume_change,
        length=260,
    )
    settings_volume_slider.set(volume_percent)
    settings_volume_slider.pack(fill=tk.X, padx=10, pady=(0, 10))

    sfx_row = tk.Frame(audio_card, bg="white")
    sfx_row.pack(fill=tk.X, padx=10, pady=(0, 4))
    tk.Label(sfx_row, text="Effect Volume", bg="white").pack(side=tk.LEFT)
    sfx_preview_var = tk.StringVar(value=f"{int(round(sfx_volume_percent))}%")
    tk.Label(sfx_row, textvariable=sfx_preview_var, bg="white", font=("Segoe UI", 9, "bold")).pack(side=tk.RIGHT)

    def on_settings_sfx_volume_change(value):
        change_sfx_volume(value)
        try:
            numeric = int(round(float(value)))
        except Exception:
            numeric = 0
        sfx_preview_var.set(f"{numeric}%")
        schedule_save(900)

    settings_sfx_slider = ttk.Scale(
        audio_card,
        from_=0,
        to=100,
        orient=tk.HORIZONTAL,
        command=on_settings_sfx_volume_change,
        length=260,
    )
    settings_sfx_slider.set(sfx_volume_percent)
    settings_sfx_slider.pack(fill=tk.X, padx=10, pady=(0, 10))

    gameplay_card = tk.Frame(settings_parent, relief=tk.GROOVE, borderwidth=1, bg="white")
    gameplay_card.pack(fill=tk.X, padx=12, pady=(0, 8))
    tk.Label(gameplay_card, text="Gameplay & Effects", font=("Segoe UI", 10, "bold"), bg="white").pack(anchor="w", padx=10, pady=(8, 4))

    effects_var = tk.BooleanVar(value=bool(effects_enabled))

    def on_toggle_effects():
        global effects_enabled
        effects_enabled = bool(effects_var.get())
        if not effects_enabled:
            clear_active_vfx()
        schedule_save(700)

    tk.Checkbutton(
        gameplay_card,
        text="Show click visual effects",
        variable=effects_var,
        command=on_toggle_effects,
        bg="white",
        activebackground="white",
    ).pack(anchor="w", padx=10, pady=(0, 8))

    sfx_enabled_var = tk.BooleanVar(value=bool(sfx_enabled))

    def on_toggle_sfx():
        global sfx_enabled
        sfx_enabled = bool(sfx_enabled_var.get())
        schedule_save(700)

    tk.Checkbutton(
        gameplay_card,
        text="Play effect sounds",
        variable=sfx_enabled_var,
        command=on_toggle_sfx,
        bg="white",
        activebackground="white",
    ).pack(anchor="w", padx=10, pady=(0, 8))

    display_card = tk.Frame(settings_parent, relief=tk.GROOVE, borderwidth=1, bg="white")
    display_card.pack(fill=tk.X, padx=12, pady=(0, 12))
    tk.Label(display_card, text="Window Size", font=("Segoe UI", 10, "bold"), bg="white").pack(anchor="w", padx=10, pady=(8, 4))

    display_row = tk.Frame(display_card, bg="white")
    display_row.pack(fill=tk.X, padx=10, pady=(0, 10))

    def set_window_size(mode):
        if mode == "compact":
            _set_window_geometry_centered(980, 860)
        elif mode == "wide":
            _set_window_geometry_centered(DEFAULT_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT)
        else:
            root.attributes("-fullscreen", True)
            return
        root.attributes("-fullscreen", False)

    tk.Button(display_row, text="Compact", width=11, command=lambda: set_window_size("compact"), bg="#eeeeee").pack(side=tk.LEFT, padx=(0, 6))
    tk.Button(display_row, text="Standard", width=11, command=lambda: set_window_size("wide"), bg="#e0f2fe").pack(side=tk.LEFT, padx=(0, 6))
    tk.Button(display_row, text="Fullscreen", width=11, command=lambda: set_window_size("fullscreen"), bg="#ede9fe").pack(side=tk.LEFT)

    interface_card = tk.Frame(settings_parent, relief=tk.GROOVE, borderwidth=1, bg="white")
    interface_card.pack(fill=tk.X, padx=12, pady=(0, 8))
    tk.Label(interface_card, text="Interface", font=("Segoe UI", 10, "bold"), bg="white").pack(anchor="w", padx=10, pady=(8, 4))

    compact_ui_var = tk.BooleanVar(value=bool(compact_ui_enabled))
    shop_sidebar_var = tk.BooleanVar(value=bool(shop_sidebar_collapsed))

    def on_toggle_compact_ui_setting():
        set_compact_ui_enabled(bool(compact_ui_var.get()), persist=True, announce=False)

    def on_toggle_shop_sidebar_setting():
        set_shop_sidebar_collapsed(bool(shop_sidebar_var.get()), persist=True, announce=False)

    tk.Checkbutton(
        interface_card,
        text="Compact UI (show more background)",
        variable=compact_ui_var,
        command=on_toggle_compact_ui_setting,
        bg="white",
        activebackground="white",
    ).pack(anchor="w", padx=10, pady=(0, 4))
    tk.Checkbutton(
        interface_card,
        text="Collapse shop sidebar",
        variable=shop_sidebar_var,
        command=on_toggle_shop_sidebar_setting,
        bg="white",
        activebackground="white",
    ).pack(anchor="w", padx=10, pady=(0, 6))
    tk.Label(
        interface_card,
        text="Hotkeys: F7 toggles Compact UI, F8 toggles Shop sidebar.",
        font=("Segoe UI", 8),
        fg=UI_TEXT_MUTED,
        bg="white",
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=10, pady=(0, 8))

    version_card = tk.Frame(settings_parent, relief=tk.GROOVE, borderwidth=1, bg="white")
    version_card.pack(fill=tk.X, padx=12, pady=(0, 8))
    tk.Label(version_card, text="About This Build", font=("Segoe UI", 10, "bold"), bg="white").pack(anchor="w", padx=10, pady=(8, 4))
    if app_build_info is None:
        version_text = "Version metadata not available in this build."
    else:
        version_text = (
            f"Version {app_build_info.version} | Build {app_build_info.build}\n"
            f"Channel: {app_build_info.channel} | Released: {app_build_info.released_at}"
        )
    tk.Label(
        version_card,
        text=version_text,
        bg="white",
        fg=UI_TEXT_MUTED,
        font=("Segoe UI", 9),
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=10, pady=(0, 6))

    def open_version_changelog():
        info = app_build_info if app_build_info is not None else load_build_info(RESOURCE_DIR)
        sections = app_changelog_sections if app_changelog_sections else load_changelog_sections(RESOURCE_DIR, info.notes_source)
        show_build_info_modal(settings_window, info, sections)

    version_btn = tk.Button(
        version_card,
        text="Version Notes",
        command=open_version_changelog,
        bg="#dbeafe",
        width=18,
    )
    version_btn.pack(anchor="w", padx=10, pady=(0, 10))
    style_action_button(version_btn, normal_bg="#dbeafe", hover_bg="#bfdbfe")

    updater_status_var = None
    updater_detail_var = None
    check_update_btn = None
    install_update_btn = None
    release_page_btn = None

    if AUTO_UPDATE_ENABLED:
        update_card = tk.Frame(settings_parent, relief=tk.GROOVE, borderwidth=1, bg="white")
        update_card.pack(fill=tk.X, padx=12, pady=(0, 8))
        tk.Label(update_card, text="Auto Update", font=("Segoe UI", 10, "bold"), bg="white").pack(anchor="w", padx=10, pady=(8, 4))

        updater_status_var = tk.StringVar(value=_update_status_summary_text())
        updater_status_label = tk.Label(
            update_card,
            textvariable=updater_status_var,
            bg="white",
            fg=UI_TEXT_MUTED,
            font=("Segoe UI", 9, "bold"),
            justify=tk.LEFT,
            anchor="w",
        )
        updater_status_label.pack(fill=tk.X, padx=10, pady=(0, 2))

        updater_detail_var = tk.StringVar(value=_update_detail_summary_text())
        updater_detail_label = tk.Label(
            update_card,
            textvariable=updater_detail_var,
            bg="white",
            fg=UI_TEXT_MUTED,
            font=("Segoe UI", 9),
            justify=tk.LEFT,
            anchor="w",
            wraplength=560,
        )
        updater_detail_label.pack(fill=tk.X, padx=10, pady=(0, 4))

        tk.Label(
            update_card,
            text="Updates come from the official release channel.",
            bg="white",
            fg="#64748b",
            font=("Segoe UI", 8),
            justify=tk.LEFT,
            anchor="w",
            wraplength=560,
        ).pack(fill=tk.X, padx=10, pady=(0, 6))

        def check_updates_now():
            run_auto_update_flow(parent=settings_window, startup=False)

        def install_update_now():
            if auto_update_ready_path and os.path.exists(auto_update_ready_path):
                install_ready_update(parent=settings_window)
                return
            run_auto_update_flow(parent=settings_window, startup=False)

        updater_buttons = tk.Frame(update_card, bg="white")
        updater_buttons.pack(fill=tk.X, padx=10, pady=(0, 10))
        check_update_btn = tk.Button(
            updater_buttons,
            text="Check for Updates",
            command=check_updates_now,
            bg="#dbeafe",
            width=17,
        )
        check_update_btn.pack(side=tk.LEFT, padx=(0, 6))
        install_update_btn = tk.Button(
            updater_buttons,
            text="Download & Install",
            command=install_update_now,
            bg="#dcfce7",
            width=17,
        )
        install_update_btn.pack(side=tk.LEFT, padx=(0, 6))
        release_page_btn = tk.Button(
            updater_buttons,
            text="Open Releases",
            command=open_update_releases_page,
            bg="#ede9fe",
            width=14,
        )
        release_page_btn.pack(side=tk.LEFT)
        style_action_button(check_update_btn, normal_bg="#dbeafe", hover_bg="#bfdbfe")
        style_action_button(install_update_btn, normal_bg="#dcfce7", hover_bg="#bbf7d0")
        style_action_button(release_page_btn, normal_bg="#ede9fe", hover_bg="#ddd6fe")

    playfab_card = tk.Frame(settings_parent, relief=tk.GROOVE, borderwidth=1, bg="white")
    playfab_card.pack(fill=tk.X, padx=12, pady=(0, 8))
    tk.Label(playfab_card, text="Online Features", font=("Segoe UI", 10, "bold"), bg="white").pack(anchor="w", padx=10, pady=(8, 4))
    tk.Label(
        playfab_card,
        text="Leaderboard and cloud backup refresh automatically while you play.",
        bg="white",
        fg=UI_TEXT_MUTED,
        font=("Segoe UI", 9),
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=10, pady=(0, 4))

    playfab_status_var = tk.StringVar(value=str(playfab_last_sync_status))
    playfab_status_label = tk.Label(
        playfab_card,
        textvariable=playfab_status_var,
        bg="white",
        fg=UI_TEXT_MUTED,
        font=("Segoe UI", 9),
        justify=tk.LEFT,
        anchor="w",
    )
    playfab_status_label.pack(fill=tk.X, padx=10, pady=(0, 6))

    playfab_cloud_status_var = tk.StringVar(value=str(playfab_cloud_status))
    playfab_cloud_status_label = tk.Label(
        playfab_card,
        textvariable=playfab_cloud_status_var,
        bg="white",
        fg=UI_TEXT_MUTED,
        font=("Segoe UI", 9),
        justify=tk.LEFT,
        anchor="w",
    )
    playfab_cloud_status_label.pack(fill=tk.X, padx=10, pady=(0, 4))

    playfab_goal_status_var = tk.StringVar(value="")
    playfab_goal_status_label = tk.Label(
        playfab_card,
        textvariable=playfab_goal_status_var,
        bg="white",
        fg="#7c3aed",
        font=("Segoe UI", 9, "bold"),
        justify=tk.LEFT,
        anchor="w",
    )
    playfab_goal_status_label.pack(fill=tk.X, padx=10, pady=(0, 6))

    display_name_settings_var = tk.StringVar(value=str(playfab_display_name or ""))
    playfab_name_row = tk.Frame(playfab_card, bg="white")
    playfab_name_row.pack(fill=tk.X, padx=10, pady=(0, 6))
    tk.Label(
        playfab_name_row,
        text="Leaderboard name:",
        bg="white",
        fg=UI_TEXT_MUTED,
        font=("Segoe UI", 9),
    ).pack(side=tk.LEFT, padx=(0, 6))
    playfab_name_entry = tk.Entry(playfab_name_row, textvariable=display_name_settings_var, width=24)
    playfab_name_entry.pack(side=tk.LEFT, padx=(0, 6))

    status_poll_job = None

    def _goal_status_text():
        snapshot = get_community_goal_snapshot()
        total_progress = _non_negative_int(snapshot.get("total_progress", 0), default=0)
        target = _non_negative_int(snapshot.get("target", PLAYFAB_PRESTIGE_MARATHON_TARGET_RESETS), default=PLAYFAB_PRESTIGE_MARATHON_TARGET_RESETS)
        remaining = _non_negative_int(snapshot.get("remaining", max(0, target - total_progress)), default=0)
        time_left_sec = _non_negative_int(snapshot.get("time_left_sec", 0), default=0)
        time_left_text = _format_duration_compact(time_left_sec)
        if bool(snapshot.get("achieved", False)):
            winner_name = str(snapshot.get("winner_name", "")).strip() or "Unknown"
            winner_score = _non_negative_int(snapshot.get("winner_score", 0), default=0)
            return (
                f"Prestige Marathon winner: {winner_name} | "
                f"Title: {PLAYFAB_PRESTIGE_MARATHON_TITLE} | "
                f"Winning contribution: {format_cookies(winner_score)} resets"
            )
        if bool(snapshot.get("window_upcoming", False)):
            start_text = format_unix_timestamp(snapshot.get("window_start_ts", 0))
            return (
                f"Prestige Marathon starts {start_text} | "
                f"Goal: {format_cookies(target)} resets in 7 days"
            )
        if bool(snapshot.get("window_ended", False)):
            return f"Prestige Marathon ended at {format_cookies(total_progress)}/{format_cookies(target)} resets"
        return (
            f"Prestige Marathon: {format_cookies(total_progress)}/{format_cookies(target)} resets "
            f"| {format_cookies(remaining)} left | {time_left_text} remaining"
        )

    def refresh_playfab_status():
        nonlocal status_poll_job
        if not settings_window.winfo_exists():
            return
        if updater_status_var is not None:
            updater_status_var.set(_update_status_summary_text())
        if updater_detail_var is not None:
            updater_detail_var.set(_update_detail_summary_text())
        if (
            check_update_btn is not None
            and install_update_btn is not None
            and release_page_btn is not None
        ):
            try:
                if not AUTO_UPDATE_ENABLED:
                    check_update_btn.config(state="disabled")
                    install_update_btn.config(state="disabled", text="Updater Disabled")
                else:
                    check_update_btn.config(
                        state=("disabled" if auto_update_check_in_progress or auto_update_download_in_progress else "normal")
                    )
                    if auto_update_download_in_progress:
                        install_update_btn.config(state="disabled", text="Downloading...")
                    elif auto_update_check_in_progress:
                        install_update_btn.config(state="disabled", text="Checking...")
                    elif auto_update_ready_path and os.path.exists(auto_update_ready_path):
                        install_update_btn.config(state="normal", text="Install Ready Update")
                    elif auto_update_available:
                        install_update_btn.config(
                            state=("normal" if getattr(sys, "frozen", False) else "disabled"),
                            text=("Download & Install" if getattr(sys, "frozen", False) else "EXE Only"),
                        )
                    else:
                        install_update_btn.config(state="disabled", text="No Update Available")
                release_page_btn.config(state=("normal" if AUTO_UPDATE_RELEASES_URL else "disabled"))
            except Exception:
                pass
        playfab_status_var.set(str(playfab_last_sync_status))
        playfab_cloud_status_var.set(str(playfab_cloud_status))
        playfab_goal_status_var.set(_goal_status_text())
        try:
            status_poll_job = settings_window.after(1200, refresh_playfab_status)
        except Exception:
            status_poll_job = None

    def sync_playfab_now():
        playfab_status_var.set("Refreshing online data...")
        start_playfab_sync(force_submit=True, reschedule=False)

    def push_cloud_now():
        playfab_cloud_status_var.set("Uploading cloud backup...")
        try:
            cloud_push_btn.config(state="disabled")
            cloud_pull_btn.config(state="disabled")
        except Exception:
            pass

        local_payload = _build_save_payload(
            timestamp=playfab_local_last_saved_ts if playfab_local_last_saved_ts > 0 else None
        )

        def task():
            return playfab_push_cloud_save(force=True, save_payload=local_payload)

        def on_success(result):
            global playfab_cloud_status, playfab_cloud_last_error
            global playfab_cloud_last_uploaded_hash, playfab_cloud_last_uploaded_ts
            global playfab_cloud_pull_done, playfab_cloud_remote_newer_available
            playfab_cloud_pull_done = True
            playfab_cloud_remote_newer_available = False
            playfab_cloud_last_error = ""
            if bool(result.get("uploaded", False)):
                playfab_cloud_last_uploaded_hash = str(result.get("hash", playfab_cloud_last_uploaded_hash))
                playfab_cloud_last_uploaded_ts = time.time()
                playfab_cloud_status = "Cloud backup uploaded."
                notify("☁️ Cloud backup uploaded.")
            else:
                playfab_cloud_status = "Cloud backup is already up to date."
            playfab_cloud_status_var.set(playfab_cloud_status)
            try:
                cloud_push_btn.config(state="normal")
                cloud_pull_btn.config(state="normal")
            except Exception:
                pass

        def on_error(exc):
            global playfab_cloud_status, playfab_cloud_last_error
            message = _format_playfab_exception(exc)
            playfab_cloud_last_error = message
            playfab_cloud_status = f"Could not upload cloud backup: {message}"
            playfab_cloud_status_var.set(playfab_cloud_status)
            notify(f"Cloud backup upload failed: {message}")
            try:
                cloud_push_btn.config(state="normal")
                cloud_pull_btn.config(state="normal")
            except Exception:
                pass

        _run_async_task(task, on_success=on_success, on_error=on_error)

    def pull_cloud_now():
        try:
            confirmed = ask_themed_yes_no(
                "Download Cloud Backup",
                "Download cloud backup and apply it to this device?\n\n"
                "This may overwrite local progress.",
                parent=settings_window,
                yes_text="Download",
                no_text="Cancel",
                icon="☁️",
                accent="#0284c7",
            )
        except Exception:
            confirmed = False
        if not confirmed:
            return

        playfab_cloud_status_var.set("Downloading cloud backup...")
        try:
            cloud_push_btn.config(state="disabled")
            cloud_pull_btn.config(state="disabled")
        except Exception:
            pass

        def task():
            return playfab_get_cloud_save()

        def on_success(result):
            global playfab_cloud_status, playfab_cloud_last_error
            global playfab_cloud_pull_done, playfab_cloud_remote_newer_available, playfab_cloud_remote_saved_ts
            playfab_cloud_pull_done = True
            playfab_cloud_last_error = ""
            if not bool(result.get("found", False)):
                playfab_cloud_status = "No cloud backup found."
                playfab_cloud_status_var.set(playfab_cloud_status)
                notify("No cloud backup found online.")
                try:
                    cloud_push_btn.config(state="normal")
                    cloud_pull_btn.config(state="normal")
                except Exception:
                    pass
                return

            remote_payload = result.get("save", {})
            try:
                remote_saved_at = float(result.get("saved_at", 0.0))
            except Exception:
                remote_saved_at = 0.0
            playfab_cloud_remote_saved_ts = remote_saved_at
            playfab_cloud_remote_newer_available = False

            local_ts = float(playfab_local_last_saved_ts or 0.0)
            if remote_saved_at > 0 and local_ts > 0 and remote_saved_at < (local_ts - 1.0):
                try:
                    keep_going = ask_themed_yes_no(
                        "Cloud Backup Is Older",
                        "The cloud backup looks older than your local save.\n"
                        "Apply the cloud backup anyway?",
                        parent=settings_window,
                        yes_text="Apply Anyway",
                        no_text="Cancel",
                        icon="⚠️",
                        accent="#f59e0b",
                    )
                except Exception:
                    keep_going = False
                if not keep_going:
                    playfab_cloud_status = "Cloud download canceled (online backup is older)."
                    playfab_cloud_status_var.set(playfab_cloud_status)
                    try:
                        cloud_push_btn.config(state="normal")
                        cloud_pull_btn.config(state="normal")
                    except Exception:
                        pass
                    return

            try:
                apply_playfab_cloud_save_payload(remote_payload, announce=False)
                playfab_cloud_status = "Cloud backup downloaded and applied."
                playfab_cloud_status_var.set(playfab_cloud_status)
                notify("☁️ Cloud backup downloaded and applied.")
                start_playfab_sync(force_submit=True, reschedule=False)
            except Exception as apply_exc:
                playfab_cloud_status = f"Could not apply cloud backup: {apply_exc}"
                playfab_cloud_status_var.set(playfab_cloud_status)
                notify(f"Cloud backup apply failed: {apply_exc}")

            try:
                cloud_push_btn.config(state="normal")
                cloud_pull_btn.config(state="normal")
            except Exception:
                pass

        def on_error(exc):
            global playfab_cloud_status, playfab_cloud_last_error
            message = _format_playfab_exception(exc)
            playfab_cloud_last_error = message
            playfab_cloud_status = f"Could not download cloud backup: {message}"
            playfab_cloud_status_var.set(playfab_cloud_status)
            notify(f"Cloud backup download failed: {message}")
            try:
                cloud_push_btn.config(state="normal")
                cloud_pull_btn.config(state="normal")
            except Exception:
                pass

        _run_async_task(task, on_success=on_success, on_error=on_error)

    def update_settings_name_now(event=None):
        raw_name = str(display_name_settings_var.get() or "")
        cleaned_name = _sanitize_playfab_display_name(raw_name)
        if not cleaned_name:
            playfab_status_var.set("Name update failed: use 3-25 visible characters.")
            notify("Leaderboard name update failed: use 3-25 visible characters.")
            return "break"

        try:
            playfab_name_update_btn.config(state="disabled")
        except Exception:
            pass
        playfab_status_var.set("Updating leaderboard display name...")

        def task():
            return playfab_update_display_name(cleaned_name)

        def on_success(updated_name):
            global playfab_last_sync_status
            _update_playfab_cached_display_name(updated_name)
            display_name_settings_var.set(updated_name)
            playfab_last_sync_status = f"Leaderboard name updated to '{updated_name}'."
            playfab_status_var.set(playfab_last_sync_status)
            notify(f"Leaderboard name updated: {updated_name}")
            schedule_save(700)
            try:
                playfab_name_update_btn.config(state="normal")
            except Exception:
                pass
            start_playfab_sync(force_submit=True, reschedule=False)

        def on_error(exc):
            message = _format_playfab_exception(exc)
            playfab_status_var.set(f"Name update failed: {message}")
            notify(f"Leaderboard name update failed: {message}")
            try:
                playfab_name_update_btn.config(state="normal")
            except Exception:
                pass

        _run_async_task(task, on_success=on_success, on_error=on_error)
        return "break"

    playfab_buttons = tk.Frame(playfab_card, bg="white")
    playfab_buttons.pack(fill=tk.X, padx=10, pady=(0, 10))
    sync_btn = tk.Button(
        playfab_buttons,
        text="Refresh",
        command=sync_playfab_now,
        bg="#dbeafe",
        width=12,
    )
    sync_btn.pack(side=tk.LEFT, padx=(0, 5))
    playfab_name_update_btn = tk.Button(
        playfab_buttons,
        text="Save Name",
        command=update_settings_name_now,
        bg="#ede9fe",
        width=12,
    )
    playfab_name_update_btn.pack(side=tk.LEFT, padx=(0, 5))
    cloud_push_btn = tk.Button(
        playfab_buttons,
        text="Upload Save",
        command=push_cloud_now,
        bg="#dcfce7",
        width=12,
    )
    cloud_push_btn.pack(side=tk.LEFT, padx=(0, 5))
    cloud_pull_btn = tk.Button(
        playfab_buttons,
        text="Download Save",
        command=pull_cloud_now,
        bg="#fef3c7",
        width=12,
    )
    cloud_pull_btn.pack(side=tk.LEFT, padx=(0, 5))
    board_btn = tk.Button(
        playfab_buttons,
        text="Open Leaderboard",
        command=open_playfab_leaderboard,
        bg="#ede9fe",
        width=12,
    )
    board_btn.pack(side=tk.LEFT)
    playfab_name_entry.bind("<Return>", update_settings_name_now)
    style_action_button(sync_btn, normal_bg="#dbeafe", hover_bg="#bfdbfe")
    style_action_button(playfab_name_update_btn, normal_bg="#ede9fe", hover_bg="#ddd6fe")
    style_action_button(cloud_push_btn, normal_bg="#dcfce7", hover_bg="#bbf7d0")
    style_action_button(cloud_pull_btn, normal_bg="#fef3c7", hover_bg="#fde68a")
    style_action_button(board_btn, normal_bg="#ede9fe", hover_bg="#ddd6fe")
    refresh_playfab_status()

    def close_settings():
        nonlocal status_poll_job
        if status_poll_job is not None:
            try:
                settings_window.after_cancel(status_poll_job)
            except Exception:
                pass
            status_poll_job = None
        settings_window.destroy()

    danger_card = tk.Frame(settings_parent, relief=tk.GROOVE, borderwidth=1, bg="white")
    danger_card.pack(fill=tk.X, padx=12, pady=(0, 12))
    tk.Label(
        danger_card,
        text="Danger Zone",
        font=("Segoe UI", 10, "bold"),
        fg="#991b1b",
        bg="white",
    ).pack(anchor="w", padx=10, pady=(8, 2))
    tk.Label(
        danger_card,
        text=(
            "Reset Progress starts a new run.\n"
            "Self-Destruct permanently deletes all game data and, in packaged builds, removes game files."
        ),
        font=("Segoe UI", 9),
        fg=UI_TEXT_MUTED,
        bg="white",
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=10, pady=(0, 6))

    def on_reset_save_clicked():
        if reset_save_data():
            close_settings()

    def on_self_destruct_clicked():
        def _after_complete():
            try:
                if settings_window.winfo_exists():
                    close_settings()
            except Exception:
                pass

        run_self_destruct_flow(parent=settings_window, on_complete=_after_complete)

    danger_row = tk.Frame(danger_card, bg="white")
    danger_row.pack(fill=tk.X, padx=10, pady=(0, 10))

    reset_btn = tk.Button(
        danger_row,
        text="Reset Progress",
        command=on_reset_save_clicked,
        bg="#fee2e2",
        fg="#7f1d1d",
        activebackground="#fecaca",
        width=16,
    )
    reset_btn.pack(side=tk.LEFT, padx=(0, 8))
    style_action_button(reset_btn, normal_bg="#fee2e2", hover_bg="#fecaca")

    destruct_btn = tk.Button(
        danger_row,
        text="Self-Destruct",
        command=on_self_destruct_clicked,
        bg="#fecaca",
        fg="#7f1d1d",
        activebackground="#fca5a5",
        width=16,
    )
    destruct_btn.pack(side=tk.LEFT, padx=(0, 0))
    style_action_button(destruct_btn, normal_bg="#fecaca", hover_bg="#fca5a5")

    tk.Label(
        danger_card,
        text="Self-Destruct requires two confirmations and an explicit typed phrase.",
        font=("Segoe UI", 8),
        fg="#7f1d1d",
        bg="white",
        justify=tk.LEFT,
        anchor="w",
    ).pack(fill=tk.X, padx=10, pady=(0, 8))

    close_settings_btn = tk.Button(
        settings_parent,
        text="Close",
        command=close_settings,
        width=UI_BUTTON_WIDTH_STANDARD,
        bg="#eeeeee",
    )
    close_settings_btn.pack(pady=(0, 12))
    style_action_button(close_settings_btn, normal_bg="#e2e8f0", hover_bg="#cbd5e1")
    settings_window.protocol("WM_DELETE_WINDOW", close_settings)
    _bind_modal_shortcuts(settings_window, close_action=close_settings, focus_widget=settings_volume_slider)
    _sync_settings_scrollregion()
    try:
        settings_window.update_idletasks()
        screen_w = settings_window.winfo_screenwidth()
        screen_h = settings_window.winfo_screenheight()
        target_w = max(640, min(760, screen_w - 80))
        target_h = max(520, min(820, screen_h - 120))
        pos_x = max(0, (screen_w - target_w) // 2)
        pos_y = max(10, (screen_h - target_h) // 6)
        settings_window.geometry(f"{target_w}x{target_h}+{pos_x}+{pos_y}")
    except Exception:
        pass

def open_quests():
    """Deprecated quest entrypoint."""
    notify("Quests are removed from this build.")


def open_backpack():
    """Legacy entrypoint kept for compatibility."""
    open_achievements()
    return

def load_skin_image(skin_key):
    """Load a skin image or create a colored placeholder"""
    def to_cookie_photo(image):
        if image is None:
            return None
        prepared = image.convert("RGBA").resize((COOKIE_BUTTON_SIZE, COOKIE_BUTTON_SIZE), Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(prepared)

    try:
        if skin_key == "cookie":
            # Prefer bundled skins/cookie.jpg, then optional root cookie.jpg.
            for cookie_candidate in (
                os.path.join(RESOURCE_DIR, "skins", "cookie.jpg"),
                os.path.join(RESOURCE_DIR, "cookie.jpg"),
            ):
                if os.path.exists(cookie_candidate):
                    return to_cookie_photo(Image.open(cookie_candidate))

        # Try to load from skins subdirectory
        skins_dir = os.path.join(RESOURCE_DIR, "skins")

        # Try PNG first, then JPG
        for ext in [".png", ".jpg"]:
            image_path = os.path.join(skins_dir, f"{skin_key}{ext}")
            if os.path.exists(image_path):
                return to_cookie_photo(Image.open(image_path))

        # Fall back to colored placeholder
        return to_cookie_photo(Image.new("RGB", (COOKIE_BUTTON_SIZE, COOKIE_BUTTON_SIZE), get_skin_color(skin_key)))
    except Exception as e:
        logger.warning("Could not load skin %s: %s", skin_key, e)
        return None

def get_skin_color(skin_key):
    """Return color for placeholder skin"""
    colors = {
        "cookie": "#8B4513",  # Brown
        "golden": "#FFD700",  # Gold
        "diamond": "#B9F2FF",  # Diamond blue
        "chocolate": "#3B2F2F",  # Dark chocolate
        "badpiggies": "#7CB342"  # Green
    }
    return colors.get(skin_key, "#8B4513")

def apply_skin(skin_key, silent=False, persist=True):
    """Apply a skin to the cookie button"""
    global current_skin, cookie_photo, button
    try:
        cookie_photo = load_skin_image(skin_key)
        if cookie_photo:
            button.config(image=cookie_photo)
            button.image = cookie_photo
            current_skin = skin_key
            if not silent:
                notify(f"Skin applied: {SKINS[skin_key]['name']}")
            if persist:
                save_game()
    except Exception as e:
        notify(f"Could not apply skin: {e}")

def apply_background(bg_key, silent=False, persist=True):
    """Apply a background to the app (image or color)"""
    global current_background, background_image_tk, background_image_pil, background_source_pil
    try:
        try:
            root.update_idletasks()
        except Exception:
            pass

        bg_color = BACKGROUNDS[bg_key]["color"]
        bg_image = load_background_image(bg_key)
        has_bg_image = bg_image is not None
        chrome_bg = UI_SURFACE if has_bg_image else bg_color

        root.config(bg=chrome_bg)
        main_frame.config(bg=chrome_bg)
        left_panel.config(bg=chrome_bg)
        try:
            top_cards_row.config(bg=chrome_bg)
        except Exception:
            pass
        for widget_name in (
            "middle_click_area",
            "bottom_controls_dock",
            "bottom_controls_row",
            "quick_actions_card",
            "actions_label",
            "actions_row_1",
            "actions_row_2",
            "merchant_amount_label",
            "merchant_amount_hint_label",
            "merchant_odds_label",
            "merchant_quickbet_frame",
            "prestige_frame",
            "prestige_status_label",
            "volume_container",
        ):
            widget = globals().get(widget_name)
            if widget is None:
                continue
            try:
                widget.config(bg=chrome_bg)
            except Exception:
                pass
        btn = globals().get("button")
        if btn is not None and btn.winfo_exists():
            _refresh_cookie_button_background()
        apply_quick_actions_transparency()
        refresh_upgrades_panel_theme(bg_color)

        if effects_canvas is not None and effects_canvas.winfo_exists():
            try:
                update_effects_canvas_bg()
            except Exception:
                pass
        if has_bg_image:
            background_image_tk = bg_image

            # Create image label behind left-panel content.
            if not hasattr(left_panel, 'bg_label') or not left_panel.bg_label.winfo_exists():
                left_panel.bg_label = tk.Label(left_panel, image=bg_image, borderwidth=0, highlightthickness=0)
                left_panel.bg_label.image = bg_image
            else:
                left_panel.bg_label.config(image=bg_image)
                left_panel.bg_label.image = bg_image
            left_panel.bg_label.place(
                x=-BACKGROUND_PARALLAX_PADDING,
                y=-BACKGROUND_PARALLAX_PADDING,
                width=bg_image.width(),
                height=bg_image.height()
            )
            left_panel.bg_label.lower()
            set_background_parallax_target(0, 0, snap=True)
            refresh_effects_canvas_backdrop(force=True)
            refresh_root_backdrop(force=True)
            refresh_faux_transparent_backdrops(force=True)
            if not silent:
                notify(f"Background applied: {BACKGROUNDS[bg_key]['name']}")
        else:
            # Fall back to color
            background_image_pil = None
            background_source_pil = None
            if hasattr(left_panel, 'bg_label'):
                try:
                    left_panel.bg_label.destroy()
                    delattr(left_panel, "bg_label")
                except Exception:
                    pass
            stop_background_parallax_loop()
            if not silent:
                notify(f"Background applied: {BACKGROUNDS[bg_key]['name']} (color)")
            set_background_parallax_target(0, 0, snap=True)
            refresh_effects_canvas_backdrop(force=True)
            refresh_root_backdrop(force=True)
            refresh_faux_transparent_backdrops(force=True)

        current_background = bg_key
        sync_effects_canvas_position()
        if persist:
            save_game()
    except Exception as e:
        notify(f"Could not apply background: {e}")

def load_background_image(bg_key):
    """Try to load background image from backgrounds folder"""
    global background_image_pil, background_source_pil

    try:
        bg_dir = os.path.join(RESOURCE_DIR, "backgrounds")

        # Try PNG first, then JPG
        for ext in [".png", ".jpg"]:
            image_path = os.path.join(bg_dir, f"{bg_key}{ext}")
            if os.path.exists(image_path):
                source = Image.open(image_path).convert("RGB")
                background_source_pil = source.copy()
                target_w = left_panel.winfo_width() if left_panel.winfo_width() > 40 else 620
                target_h = left_panel.winfo_height() if left_panel.winfo_height() > 40 else 760
                target_w += BACKGROUND_PARALLAX_PADDING * 2
                target_h += BACKGROUND_PARALLAX_PADDING * 2
                img = _render_widget_background_from_source(
                    source,
                    left_panel,
                    fallback_size=(target_w, target_h),
                )
                if img is None:
                    img = _fit_image_cover(source, target_w, target_h)
                if img is None:
                    continue
                if img.size != (target_w, target_h):
                    img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
                background_image_pil = img.copy()
                return ImageTk.PhotoImage(img)
        background_image_pil = None
        background_source_pil = None
        return None
    except Exception as e:
        background_image_pil = None
        background_source_pil = None
        logger.warning("Could not load background image %s: %s", bg_key, e)
        return None

def queue_background_resize_refresh(event=None):
    """Re-fit active background image after window resize."""
    global background_resize_job
    sync_effects_canvas_position()
    if not current_background:
        return
    try:
        if background_resize_job is not None:
            root.after_cancel(background_resize_job)
    except Exception:
        pass
    try:
        background_resize_job = root.after(150, refresh_background_after_resize)
    except Exception:
        background_resize_job = None

def refresh_background_after_resize():
    global background_resize_job
    background_resize_job = None
    try:
        apply_background(current_background, silent=True, persist=False)
    except Exception:
        pass

def open_skin_shop():
    skin_shop_window = tk.Toplevel(root)
    apply_standard_modal_shell(skin_shop_window)
    skin_shop_window.title("Skin/Background Shop")
    skin_shop_window.minsize(520, 560)

    title_label = tk.Label(skin_shop_window, text="Skin/Background Shop", font=("Segoe UI", 14, "bold"))
    title_label.pack(pady=(10, 6))

    sort_values = ("Price: Low -> High", "Price: High -> Low")
    sort_var = tk.StringVar(value=sort_values[0])

    controls = tk.Frame(skin_shop_window)
    controls.pack(fill=tk.X, padx=10, pady=(0, 8))
    tk.Label(controls, text="Sort by:", font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
    sort_combo = ttk.Combobox(controls, state="readonly", values=sort_values, textvariable=sort_var, width=20)
    sort_combo.pack(side=tk.LEFT, padx=(6, 0))

    summary_var = tk.StringVar(value="")
    summary_label = tk.Label(
        skin_shop_window,
        textvariable=summary_var,
        font=("Segoe UI", 9),
        fg=UI_TEXT_MUTED,
        anchor="w",
    )
    summary_label.pack(fill=tk.X, padx=10, pady=(0, 8))

    lists_shell = tk.Frame(skin_shop_window)
    lists_shell.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

    lists_canvas = tk.Canvas(lists_shell, highlightthickness=0, borderwidth=0)
    lists_scrollbar = ttk.Scrollbar(lists_shell, orient="vertical", command=lists_canvas.yview)
    lists_content = tk.Frame(lists_canvas)
    lists_window_id = lists_canvas.create_window((0, 0), window=lists_content, anchor="nw")
    lists_canvas.configure(yscrollcommand=lists_scrollbar.set)

    lists_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    lists_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    def on_lists_content_configure(_event=None):
        try:
            lists_canvas.configure(scrollregion=lists_canvas.bbox("all"))
        except Exception:
            pass

    def on_lists_canvas_configure(event=None):
        if event is None:
            return
        try:
            lists_canvas.itemconfigure(lists_window_id, width=event.width)
        except Exception:
            pass

    def on_lists_mousewheel(event):
        steps = _mousewheel_steps_from_event(event)
        if steps != 0:
            lists_canvas.yview_scroll(steps, "units")
            return "break"
        return None

    lists_content.bind("<Configure>", on_lists_content_configure)
    lists_canvas.bind("<Configure>", on_lists_canvas_configure)
    lists_canvas.bind("<Enter>", lambda _event: lists_canvas.bind_all("<MouseWheel>", on_lists_mousewheel))
    lists_canvas.bind("<Leave>", lambda _event: lists_canvas.unbind_all("<MouseWheel>"))
    lists_canvas.bind("<Enter>", lambda _event: lists_canvas.bind_all("<Button-4>", on_lists_mousewheel), add="+")
    lists_canvas.bind("<Enter>", lambda _event: lists_canvas.bind_all("<Button-5>", on_lists_mousewheel), add="+")
    lists_canvas.bind("<Leave>", lambda _event: lists_canvas.unbind_all("<Button-4>"), add="+")
    lists_canvas.bind("<Leave>", lambda _event: lists_canvas.unbind_all("<Button-5>"), add="+")

    skins_label = tk.Label(lists_content, text="Cookie Skins", font=("Segoe UI", 11, "bold"))
    skins_label.pack(anchor="w", padx=2, pady=(0, 4))
    skins_list = tk.Frame(lists_content)
    skins_list.pack(fill=tk.X, padx=2)

    bg_label = tk.Label(lists_content, text="Backgrounds", font=("Segoe UI", 11, "bold"))
    bg_label.pack(anchor="w", padx=2, pady=(10, 4))
    backgrounds_list = tk.Frame(lists_content)
    backgrounds_list.pack(fill=tk.X, padx=2)

    def sorted_entries(data_map):
        descending = sort_var.get() == sort_values[1]
        if descending:
            return sorted(
                data_map.items(),
                key=lambda item: (-int(item[1].get("price", 0)), item[1].get("name", item[0]).lower()),
            )
        return sorted(
            data_map.items(),
            key=lambda item: (int(item[1].get("price", 0)), item[1].get("name", item[0]).lower()),
        )

    def refresh_all_rows():
        for container in (skins_list, backgrounds_list):
            for child in container.winfo_children():
                child.destroy()

        summary_var.set(
            f"Owned skins: {len(backpack['skins'])}/{len(SKINS)} | "
            f"Owned backgrounds: {len(backpack['backgrounds'])}/{len(BACKGROUNDS)}"
        )

        for skin_key, skin_data in sorted_entries(SKINS):
            skin_name = skin_data["name"]
            skin_price = int(skin_data["price"])
            price_text, display_skin_price = format_price_with_modifiers(
                skin_price,
                include_prestige_discount=False,
            )
            owned = skin_key in backpack["skins"]
            equipped = current_skin == skin_key

            row = tk.Frame(skins_list, relief=tk.GROOVE, borderwidth=1, bg="white")
            row.pack(fill=tk.X, pady=3)
            info_text = f"{skin_name}\nPrice: {price_text}"
            tk.Label(row, text=info_text, justify=tk.LEFT, anchor="w", bg="white", font=("Segoe UI", 9)).pack(
                side=tk.LEFT, fill=tk.X, expand=True, padx=8, pady=6
            )

            if owned:
                if equipped:
                    tk.Button(
                        row,
                        text="Equipped",
                        state="disabled",
                        width=UI_BUTTON_WIDTH_STANDARD,
                        bg="#c8e6c9",
                        disabledforeground="#2e7d32",
                    ).pack(side=tk.RIGHT, padx=8)
                else:
                    tk.Button(
                        row,
                        text="Use",
                        width=UI_BUTTON_WIDTH_STANDARD,
                        bg="#b2ebf2",
                        command=lambda sk=skin_key: (apply_skin(sk), refresh_all_rows()),
                    ).pack(side=tk.RIGHT, padx=8)
            else:
                def buy_skin(sk=skin_key, base_price=skin_price, name=skin_name):
                    price = apply_purchase_price_modifiers(base_price, include_prestige_discount=False)
                    if spend_cookies(price):
                        backpack["skins"].add(sk)
                        consume_bad_luck_purchase()
                        play_sfx("buy")
                        update_display()
                        check_achievements()
                        save_game()
                        try:
                            skin_shop_window.attributes("-disabled", True)
                        except Exception:
                            pass

                        def done():
                            try:
                                skin_shop_window.attributes("-disabled", False)
                            except Exception:
                                pass
                            refresh_all_rows()

                        play_shop_purchase_shimmer(skin_shop_window, on_done=done)
                        notify(f"Purchased: {name}")
                    else:
                        notify(
                            f"Not enough cookies. Need {format_cookies(price)}. "
                            f"You have {format_cookies(clicks)}."
                        )

                tk.Button(
                    row,
                    text=f"Buy ({format_cookies(display_skin_price)})",
                    width=UI_BUTTON_WIDTH_STANDARD,
                    bg="#fff9c4",
                    command=buy_skin,
                ).pack(side=tk.RIGHT, padx=8)

        for bg_key, bg_data in sorted_entries(BACKGROUNDS):
            bg_name = bg_data["name"]
            bg_price = int(bg_data["price"])
            price_text, display_bg_price = format_price_with_modifiers(
                bg_price,
                include_prestige_discount=False,
            )
            owned = bg_key in backpack["backgrounds"]
            equipped = current_background == bg_key

            row = tk.Frame(backgrounds_list, relief=tk.GROOVE, borderwidth=1, bg="white")
            row.pack(fill=tk.X, pady=3)
            info_text = f"{bg_name}\nPrice: {price_text}"
            tk.Label(row, text=info_text, justify=tk.LEFT, anchor="w", bg="white", font=("Segoe UI", 9)).pack(
                side=tk.LEFT, fill=tk.X, expand=True, padx=8, pady=6
            )

            if owned:
                if equipped:
                    tk.Button(
                        row,
                        text="Equipped",
                        state="disabled",
                        width=UI_BUTTON_WIDTH_STANDARD,
                        bg="#c8e6c9",
                        disabledforeground="#2e7d32",
                    ).pack(side=tk.RIGHT, padx=8)
                else:
                    tk.Button(
                        row,
                        text="Use",
                        width=UI_BUTTON_WIDTH_STANDARD,
                        bg="#b2ebf2",
                        command=lambda bk=bg_key: (apply_background(bk), refresh_all_rows()),
                    ).pack(side=tk.RIGHT, padx=8)
            else:
                def buy_bg(bk=bg_key, base_price=bg_price, name=bg_name):
                    price = apply_purchase_price_modifiers(base_price, include_prestige_discount=False)
                    if spend_cookies(price):
                        backpack["backgrounds"].add(bk)
                        consume_bad_luck_purchase()
                        play_sfx("buy")
                        update_display()
                        check_achievements()
                        save_game()
                        try:
                            skin_shop_window.attributes("-disabled", True)
                        except Exception:
                            pass

                        def done():
                            try:
                                skin_shop_window.attributes("-disabled", False)
                            except Exception:
                                pass
                            refresh_all_rows()

                        play_shop_purchase_shimmer(skin_shop_window, on_done=done)
                        notify(f"Purchased background: {name}")
                    else:
                        notify(
                            f"Not enough cookies. Need {format_cookies(price)}. "
                            f"You have {format_cookies(clicks)}."
                        )

                tk.Button(
                    row,
                    text=f"Buy ({format_cookies(display_bg_price)})",
                    width=UI_BUTTON_WIDTH_STANDARD,
                    bg="#fff9c4",
                    command=buy_bg,
                ).pack(side=tk.RIGHT, padx=8)

        on_lists_content_configure()

    sort_combo.bind("<<ComboboxSelected>>", lambda _event: refresh_all_rows())
    refresh_all_rows()
    close_row = tk.Frame(skin_shop_window)
    close_row.pack(fill=tk.X, padx=10, pady=(0, 10))
    close_btn = tk.Button(close_row, text="Close", width=UI_BUTTON_WIDTH_STANDARD, command=skin_shop_window.destroy)
    close_btn.pack(side=tk.RIGHT)
    style_action_button(close_btn, normal_bg="#e2e8f0", hover_bg="#cbd5e1")
    skin_shop_window.protocol("WM_DELETE_WINDOW", skin_shop_window.destroy)
    _bind_modal_shortcuts(skin_shop_window, close_action=skin_shop_window.destroy, default_button=close_btn, focus_widget=sort_combo)
    auto_fit_toplevel_to_content(skin_shop_window, min_width=540, min_height=620)

def play_song(song_key, silent=False, persist=True, loop=True, keep_playlist=False):
    global current_song, starter_playlist_active
    if not AUDIO_AVAILABLE:
        if not silent:
            notify("Audio is disabled on this system.")
        return False
    if str(song_key or "").strip() in _dimension_locked_song_keys(_active_dimension_id()):
        if not silent:
            notify("This song can only be used in the Paradox Dimension.")
        return False
    if not keep_playlist:
        starter_playlist_active = False
        _cancel_music_playlist_job()
    try:
        music_path = os.path.join(SONGS_DIR, f"{song_key}.mp3")
        if not os.path.exists(music_path):
            if not silent:
                notify(f"Could not load {song_key}.mp3: file not found.")
            return False
        pygame.mixer.music.load(music_path)
        pygame.mixer.music.play(-1 if loop else 0)
        current_song = song_key
        if not silent:
            notify(f"Now playing: {SONGS[song_key]['name']}")
        if persist:
            save_game()
        if keep_playlist and not loop:
            _schedule_music_playlist_poll()
        return True
    except Exception as e:
        if not silent:
            notify(f"Could not load {song_key}.mp3: {e}")
        return False


def open_chrono_shard_shop():
    _enforce_dimension_state_invariants()
    if not _is_chrono_rift_unlocked():
        notify("Chrono Shop unlocks after opening the Paradox Dimension.")
        return
    if not _should_show_chrono_ui():
        notify("Chrono Shop is only available inside the Paradox Dimension.")
        return
    _normalize_chrono_shop_state()
    shop_window = tk.Toplevel(root)
    apply_standard_modal_shell(shop_window)
    shop_window.title("Chrono Shard Shop")
    shop_window.transient(root)
    shop_window.minsize(760, 620)

    shell = tk.Frame(
        shop_window,
        bg="#09051a",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#581c87",
    )
    shell.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
    tk.Frame(shell, bg="#7c3aed", height=4).pack(fill=tk.X, side=tk.TOP)

    header = tk.Frame(shell, bg="#09051a")
    header.pack(fill=tk.X, padx=14, pady=(10, 6))
    tk.Label(
        header,
        text="⏳",
        font=("Segoe UI Emoji", 18),
        bg="#09051a",
        fg="#f5f3ff",
    ).pack(side=tk.LEFT)
    tk.Label(
        header,
        text="Chrono Shard Shop",
        font=("Segoe UI", 13, "bold"),
        bg="#09051a",
        fg="#e9d5ff",
        anchor="w",
    ).pack(side=tk.LEFT, padx=(8, 0))

    tk.Label(
        shell,
        text=(
            "Spend Chrono Shards earned from Rift Events. "
            "Most upgrades boost Paradox Dimension power directly."
        ),
        font=("Segoe UI", 9),
        bg="#09051a",
        fg="#c4b5fd",
        anchor="w",
        justify=tk.LEFT,
        wraplength=700,
    ).pack(fill=tk.X, padx=14, pady=(0, 8))

    summary_var = tk.StringVar(value="")
    cadence_var = tk.StringVar(value="")
    tk.Label(
        shell,
        textvariable=summary_var,
        font=("Segoe UI", 10, "bold"),
        bg="#09051a",
        fg="#d8b4fe",
        anchor="w",
    ).pack(fill=tk.X, padx=14, pady=(0, 2))
    tk.Label(
        shell,
        textvariable=cadence_var,
        font=("Segoe UI", 9),
        bg="#09051a",
        fg="#a78bfa",
        anchor="w",
    ).pack(fill=tk.X, padx=14, pady=(0, 10))

    list_shell = tk.Frame(
        shell,
        bg="#111827",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#1f2937",
    )
    list_shell.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 10))

    list_canvas = tk.Canvas(list_shell, bg="#111827", highlightthickness=0, borderwidth=0)
    list_scrollbar = ttk.Scrollbar(list_shell, orient="vertical", command=list_canvas.yview)
    list_canvas.configure(yscrollcommand=list_scrollbar.set)
    list_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), pady=8)
    list_scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 8), pady=8)

    rows_host = tk.Frame(list_canvas, bg="#111827")
    rows_window_id = list_canvas.create_window((0, 0), window=rows_host, anchor="nw")

    def _sync_rows_scroll(_event=None):
        try:
            list_canvas.configure(scrollregion=list_canvas.bbox("all"))
            list_canvas.itemconfigure(rows_window_id, width=max(1, int(list_canvas.winfo_width())))
        except Exception:
            pass

    def _rows_mousewheel(event):
        steps = _mousewheel_steps_from_event(event)
        if steps != 0:
            try:
                list_canvas.yview_scroll(steps, "units")
            except Exception:
                pass
        return "break"

    rows_host.bind("<Configure>", _sync_rows_scroll, add="+")
    list_canvas.bind("<Configure>", _sync_rows_scroll, add="+")
    list_canvas.bind("<Enter>", lambda _event: list_canvas.bind_all("<MouseWheel>", _rows_mousewheel), add="+")
    list_canvas.bind("<Leave>", lambda _event: list_canvas.unbind_all("<MouseWheel>"), add="+")
    list_canvas.bind("<Enter>", lambda _event: list_canvas.bind_all("<Button-4>", _rows_mousewheel), add="+")
    list_canvas.bind("<Enter>", lambda _event: list_canvas.bind_all("<Button-5>", _rows_mousewheel), add="+")
    list_canvas.bind("<Leave>", lambda _event: list_canvas.unbind_all("<Button-4>"), add="+")
    list_canvas.bind("<Leave>", lambda _event: list_canvas.unbind_all("<Button-5>"), add="+")

    level_vars = {}
    effect_vars = {}
    cost_vars = {}
    buy_buttons = {}

    def _create_row(upgrade_id, cfg, accent):
        row = tk.Frame(
            rows_host,
            bg="#1f2937",
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=str(accent),
        )
        row.pack(fill=tk.X, padx=2, pady=(0, 8))

        top = tk.Frame(row, bg="#1f2937")
        top.pack(fill=tk.X, padx=10, pady=(8, 2))
        tk.Label(
            top,
            text=f"{cfg.get('icon', '⏳')} {cfg.get('name', upgrade_id)}",
            font=("Segoe UI", 10, "bold"),
            bg="#1f2937",
            fg="#f8fafc",
            anchor="w",
        ).pack(side=tk.LEFT)

        level_var = tk.StringVar(value="")
        level_vars[upgrade_id] = level_var
        tk.Label(
            top,
            textvariable=level_var,
            font=("Segoe UI", 9, "bold"),
            bg="#1f2937",
            fg="#d8b4fe",
            anchor="e",
        ).pack(side=tk.RIGHT)

        tk.Label(
            row,
            text=str(cfg.get("desc", "")),
            font=("Segoe UI", 9),
            bg="#1f2937",
            fg="#cbd5e1",
            anchor="w",
            justify=tk.LEFT,
            wraplength=640,
        ).pack(fill=tk.X, padx=10, pady=(0, 4))

        effect_var = tk.StringVar(value="")
        effect_vars[upgrade_id] = effect_var
        tk.Label(
            row,
            textvariable=effect_var,
            font=("Segoe UI", 9, "bold"),
            bg="#1f2937",
            fg="#93c5fd",
            anchor="w",
            justify=tk.LEFT,
            wraplength=640,
        ).pack(fill=tk.X, padx=10, pady=(0, 6))

        footer = tk.Frame(row, bg="#1f2937")
        footer.pack(fill=tk.X, padx=10, pady=(0, 8))
        cost_var = tk.StringVar(value="")
        cost_vars[upgrade_id] = cost_var
        tk.Label(
            footer,
            textvariable=cost_var,
            font=("Segoe UI", 9, "bold"),
            bg="#1f2937",
            fg="#fde68a",
            anchor="w",
        ).pack(side=tk.LEFT)

        buy_btn = tk.Button(footer, text="Buy", width=16)
        style_action_button(buy_btn, normal_bg="#ddd6fe", hover_bg="#c4b5fd")
        buy_btn.pack(side=tk.RIGHT)
        buy_buttons[upgrade_id] = buy_btn

    _create_row("shard_magnet", CHRONO_SHOP_UPGRADES["shard_magnet"], "#7c3aed")
    _create_row("rift_forge", CHRONO_SHOP_UPGRADES["rift_forge"], "#a855f7")
    _create_row("phase_tapper", CHRONO_SHOP_UPGRADES["phase_tapper"], "#9333ea")
    _create_row("anomaly_brain", CHRONO_SHOP_UPGRADES["anomaly_brain"], "#7e22ce")
    _create_row("rift_beacon", CHRONO_SHOP_UPGRADES["rift_beacon"], "#6d28d9")

    refresh_job = {"id": None}

    def refresh_shop_view():
        if shop_window is None or not shop_window.winfo_exists():
            refresh_job["id"] = None
            return

        _normalize_chrono_shop_state()
        active_dim = _active_dimension_id()
        in_paradox = active_dim == CHRONO_RIFT_ID
        summary_var.set(
            f"Chrono Shards: {format_chrono_shards(chrono_shards)}"
            + ("  |  Dimension: Paradox" if in_paradox else "  |  Dimension: Default")
        )
        delay_min, delay_max = get_rift_event_delay_window_ms()
        cadence_var.set(
            "Rift Events appear every "
            f"{_format_duration_compact(int(delay_min / 1000))} - "
            f"{_format_duration_compact(int(delay_max / 1000))} in Paradox Dimension."
        )

        for upgrade_id, cfg in CHRONO_SHOP_UPGRADES.items():
            level = int(get_chrono_shop_level(upgrade_id))
            max_level = max(0, int(cfg.get("max_level", 0)))
            level_vars[upgrade_id].set(f"Lv {level}/{max_level}")

            if upgrade_id == "shard_magnet":
                current = get_chrono_shop_multiplier("shard_magnet")
                next_value = 1.0 + (float(cfg.get("step", 0.0)) * min(max_level, level + 1))
                effect_vars[upgrade_id].set(
                    f"Rift shard payout: x{current:.2f}"
                    + ("" if level >= max_level else f" -> x{next_value:.2f}")
                )
            elif upgrade_id == "rift_forge":
                current = get_chrono_shop_multiplier("rift_forge")
                next_value = 1.0 + (float(cfg.get("step", 0.0)) * min(max_level, level + 1))
                effect_vars[upgrade_id].set(
                    f"Paradox passive CPS: x{current:.2f}"
                    + ("" if level >= max_level else f" -> x{next_value:.2f}")
                )
            elif upgrade_id == "phase_tapper":
                current = get_chrono_shop_multiplier("phase_tapper")
                next_value = 1.0 + (float(cfg.get("step", 0.0)) * min(max_level, level + 1))
                effect_vars[upgrade_id].set(
                    f"Paradox click value: x{current:.2f}"
                    + ("" if level >= max_level else f" -> x{next_value:.2f}")
                )
            elif upgrade_id == "anomaly_brain":
                current = get_chrono_shop_multiplier("anomaly_brain")
                next_value = 1.0 + (float(cfg.get("step", 0.0)) * min(max_level, level + 1))
                effect_vars[upgrade_id].set(
                    f"Paradox XP gain: x{current:.2f}"
                    + ("" if level >= max_level else f" -> x{next_value:.2f}")
                )
            elif upgrade_id == "rift_beacon":
                current = (1.0 - get_rift_event_delay_scale()) * 100.0
                next_scale = max(
                    0.42,
                    1.0 - (float(cfg.get("step", 0.0)) * min(max_level, level + 1)),
                )
                next_value = (1.0 - next_scale) * 100.0
                effect_vars[upgrade_id].set(
                    f"Rift Event speed-up: {current:.0f}%"
                    + ("" if level >= max_level else f" -> {next_value:.0f}%")
                )

            btn = buy_buttons.get(upgrade_id)
            if level >= max_level:
                cost_vars[upgrade_id].set("MAX")
                try:
                    btn.config(text="MAX", state="disabled")
                except Exception:
                    pass
                continue

            cost = int(chrono_shop_upgrade_cost(upgrade_id, level=level))
            cost_vars[upgrade_id].set(f"Cost: {format_chrono_shards(cost)} shards")
            can_afford = int(chrono_shards) >= cost
            try:
                btn.config(
                    text=f"Buy ({format_chrono_shards(cost)})",
                    state=("normal" if can_afford else "disabled"),
                    command=lambda up_id=upgrade_id: _buy_upgrade(up_id),
                )
            except Exception:
                pass

        _sync_rows_scroll()
        try:
            refresh_job["id"] = shop_window.after(350, refresh_shop_view)
        except Exception:
            refresh_job["id"] = None

    def _buy_upgrade(upgrade_id):
        did_buy = bool(buy_chrono_shop_upgrade(upgrade_id))
        if not did_buy:
            return
        play_sfx("buy")
        try:
            shop_window.attributes("-disabled", True)
        except Exception:
            pass

        def done():
            try:
                shop_window.attributes("-disabled", False)
            except Exception:
                pass
            refresh_shop_view()

        play_shop_purchase_shimmer(shop_window, on_done=done)

    button_row = tk.Frame(shell, bg="#09051a")
    button_row.pack(fill=tk.X, padx=14, pady=(0, 10))

    close_btn = tk.Button(button_row, text="Close", width=UI_BUTTON_WIDTH_STANDARD, command=shop_window.destroy)
    style_action_button(close_btn, normal_bg="#e2e8f0", hover_bg="#cbd5e1")
    close_btn.pack(side=tk.RIGHT)

    dimensions_btn = tk.Button(
        button_row,
        text="Dimensions",
        width=UI_BUTTON_WIDTH_STANDARD,
        command=open_dimensions_menu,
    )
    style_action_button(dimensions_btn, normal_bg="#ddd6fe", hover_bg="#c4b5fd")
    dimensions_btn.pack(side=tk.RIGHT, padx=(0, 8))

    def _on_close():
        if refresh_job["id"] is not None:
            try:
                shop_window.after_cancel(refresh_job["id"])
            except Exception:
                pass
            refresh_job["id"] = None
        try:
            shop_window.destroy()
        except Exception:
            pass

    shop_window.protocol("WM_DELETE_WINDOW", _on_close)
    _bind_modal_shortcuts(shop_window, close_action=_on_close, default_button=close_btn, focus_widget=close_btn)
    auto_fit_toplevel_to_content(shop_window, min_width=760, min_height=620)
    refresh_shop_view()


def open_shop():
    if _maybe_reveal_secret_song():
        notify("A secret song has appeared in the Song Shop!")
        schedule_save(500)

    shop_window = tk.Toplevel(root)
    apply_standard_modal_shell(shop_window)
    shop_window.title("Song Shop")
    shop_window.geometry("500x620")
    shop_window.minsize(440, 460)

    shop_label = tk.Label(shop_window, text="Song Shop", font=("Segoe UI", 14, "bold"))
    shop_label.pack(pady=(10, 6))

    sort_values = ("Price: Low -> High", "Price: High -> Low")
    sort_var = tk.StringVar(value=sort_values[0])

    controls = tk.Frame(shop_window)
    controls.pack(fill=tk.X, padx=10, pady=(0, 8))
    tk.Label(controls, text="Sort by:", font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
    sort_combo = ttk.Combobox(controls, state="readonly", values=sort_values, textvariable=sort_var, width=20)
    sort_combo.pack(side=tk.LEFT, padx=(6, 0))

    summary_var = tk.StringVar(value="")
    summary_label = tk.Label(shop_window, textvariable=summary_var, font=("Segoe UI", 9), fg=UI_TEXT_MUTED)
    summary_label.pack(fill=tk.X, padx=10, pady=(0, 8))

    list_shell = tk.Frame(shop_window)
    list_shell.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

    list_canvas = tk.Canvas(list_shell, highlightthickness=0, borderwidth=0)
    list_scrollbar = ttk.Scrollbar(list_shell, orient="vertical", command=list_canvas.yview)
    list_content = tk.Frame(list_canvas)
    list_window_id = list_canvas.create_window((0, 0), window=list_content, anchor="nw")
    list_canvas.configure(yscrollcommand=list_scrollbar.set)

    list_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    list_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    def on_list_content_configure(_event=None):
        try:
            list_canvas.configure(scrollregion=list_canvas.bbox("all"))
        except Exception:
            pass

    def on_list_canvas_configure(event=None):
        if event is None:
            return
        try:
            list_canvas.itemconfigure(list_window_id, width=event.width)
        except Exception:
            pass

    def on_list_mousewheel(event):
        steps = _mousewheel_steps_from_event(event)
        if steps != 0:
            list_canvas.yview_scroll(steps, "units")
            return "break"
        return None

    list_content.bind("<Configure>", on_list_content_configure)
    list_canvas.bind("<Configure>", on_list_canvas_configure)
    list_canvas.bind("<Enter>", lambda _event: list_canvas.bind_all("<MouseWheel>", on_list_mousewheel))
    list_canvas.bind("<Leave>", lambda _event: list_canvas.unbind_all("<MouseWheel>"))
    list_canvas.bind("<Enter>", lambda _event: list_canvas.bind_all("<Button-4>", on_list_mousewheel), add="+")
    list_canvas.bind("<Enter>", lambda _event: list_canvas.bind_all("<Button-5>", on_list_mousewheel), add="+")
    list_canvas.bind("<Leave>", lambda _event: list_canvas.unbind_all("<Button-4>"), add="+")
    list_canvas.bind("<Leave>", lambda _event: list_canvas.unbind_all("<Button-5>"), add="+")

    songs_list = tk.Frame(list_content)
    songs_list.pack(fill=tk.X, padx=2)

    def sorted_songs():
        visible_songs = _visible_song_items()
        active_dimension_id = _active_dimension_id()
        free_order = {
            song_key: idx
            for idx, song_key in enumerate(_available_free_song_keys_for_dimension(active_dimension_id))
        }
        descending = sort_var.get() == sort_values[1]
        if descending:
            return sorted(
                visible_songs,
                key=lambda item: (
                    -int(
                        _song_effective_base_price(
                            item[0],
                            item[1].get("price", 0),
                            dimension_id=active_dimension_id,
                        )
                    ),
                    int(free_order.get(item[0], 9999)),
                    item[1].get("name", item[0]).lower(),
                ),
            )
        return sorted(
            visible_songs,
            key=lambda item: (
                int(
                    _song_effective_base_price(
                        item[0],
                        item[1].get("price", 0),
                        dimension_id=active_dimension_id,
                    )
                ),
                int(free_order.get(item[0], 9999)),
                item[1].get("name", item[0]).lower(),
            ),
        )

    def refresh_song_rows():
        for child in songs_list.winfo_children():
            child.destroy()

        visible_song_count = len(_visible_song_items())
        owned_visible = sum(1 for song_key in backpack["songs"] if song_key in dict(_visible_song_items()))
        summary_var.set(f"Owned songs: {owned_visible}/{visible_song_count}")

        for song_key, song_data in sorted_songs():
            song_name = song_data["name"]
            song_price = _song_effective_base_price(
                song_key,
                song_data.get("price", 0),
                dimension_id=_active_dimension_id(),
            )
            price_text, display_song_price = format_price_with_modifiers(
                song_price,
                include_prestige_discount=False,
            )
            owned = song_key in backpack["songs"]
            active = current_song == song_key

            row = tk.Frame(songs_list, relief=tk.GROOVE, borderwidth=1, bg="white")
            row.pack(fill=tk.X, pady=3)
            info_text = f"{song_name}\nPrice: {price_text}"
            tk.Label(row, text=info_text, justify=tk.LEFT, anchor="w", bg="white", font=("Segoe UI", 9)).pack(
                side=tk.LEFT, fill=tk.X, expand=True, padx=8, pady=6
            )

            if owned:
                if active:
                    tk.Button(
                        row,
                        text="Playing",
                        state="disabled",
                        width=UI_BUTTON_WIDTH_STANDARD,
                        bg="#c8e6c9",
                        disabledforeground="#2e7d32",
                    ).pack(side=tk.RIGHT, padx=8)
                else:
                    tk.Button(
                        row,
                        text="Play",
                        width=UI_BUTTON_WIDTH_STANDARD,
                        bg="#b2ebf2",
                        command=lambda sk=song_key: (play_song(sk), refresh_song_rows()),
                    ).pack(side=tk.RIGHT, padx=8)
            else:
                def buy_song(sk=song_key, base_price=song_price, name=song_name):
                    base_price = _song_effective_base_price(
                        sk,
                        base_price,
                        dimension_id=_active_dimension_id(),
                    )
                    price = apply_purchase_price_modifiers(base_price, include_prestige_discount=False)
                    if spend_cookies(price):
                        backpack["songs"].add(sk)
                        consume_bad_luck_purchase()
                        play_sfx("buy")
                        update_display()
                        check_achievements()
                        save_game()
                        try:
                            shop_window.attributes("-disabled", True)
                        except Exception:
                            pass

                        def done():
                            try:
                                shop_window.attributes("-disabled", False)
                            except Exception:
                                pass
                            refresh_song_rows()

                        play_shop_purchase_shimmer(shop_window, on_done=done)
                        notify(f"Purchased: {name}")
                    else:
                        notify(
                            f"Not enough cookies. Need {format_cookies(price)}. "
                            f"You have {format_cookies(clicks)}."
                        )

                tk.Button(
                    row,
                    text=f"Buy ({format_cookies(display_song_price)})",
                    width=UI_BUTTON_WIDTH_STANDARD,
                    bg="#fff9c4",
                    command=buy_song,
                ).pack(side=tk.RIGHT, padx=8)

        on_list_content_configure()

    sort_combo.bind("<<ComboboxSelected>>", lambda _event: refresh_song_rows())
    refresh_song_rows()
    close_row = tk.Frame(shop_window)
    close_row.pack(fill=tk.X, padx=10, pady=(0, 10))
    close_btn = tk.Button(close_row, text="Close", width=UI_BUTTON_WIDTH_STANDARD, command=shop_window.destroy)
    close_btn.pack(side=tk.RIGHT)
    style_action_button(close_btn, normal_bg="#e2e8f0", hover_bg="#cbd5e1")
    shop_window.protocol("WM_DELETE_WINDOW", shop_window.destroy)
    _bind_modal_shortcuts(shop_window, close_action=shop_window.destroy, default_button=close_btn, focus_widget=sort_combo)
    auto_fit_toplevel_to_content(shop_window, min_width=500, min_height=620)

# Load cookie image
try:
    def _to_default_cookie_photo(image):
        prepared = image.convert("RGBA").resize((COOKIE_BUTTON_SIZE, COOKIE_BUTTON_SIZE), Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(prepared)

    cookie_candidates = (
        os.path.join(RESOURCE_DIR, "skins", "cookie.jpg"),
        os.path.join(RESOURCE_DIR, "cookie.jpg"),
    )
    cookie_path = None
    for candidate in cookie_candidates:
        if os.path.exists(candidate):
            cookie_path = candidate
            break
    if cookie_path:
        cookie_image = Image.open(cookie_path)
        cookie_photo = _to_default_cookie_photo(cookie_image)
        current_skin = "cookie"
        backpack["skins"].add("cookie")
    else:
        cookie_photo = None
except Exception as e:
    logger.warning("Could not load cookie.jpg: %s", e)
    cookie_photo = None

# Ensure free starter songs are always owned (actual playback is chosen after save load).
_ensure_default_free_songs_owned()

# Set initial background
root.config(bg=UI_SURFACE)
backpack["backgrounds"].add("white")

# Load saved game (if any) and initialize XP bar
load_game()

middle_click_area = None

button = tk.Button(
    left_panel,
    image=cookie_photo if cookie_photo else None,
    text="Click Me" if not cookie_photo else "",
    command=increment_clicks,
    bg=left_panel.cget("bg"),
    fg=UI_TEXT_PRIMARY,
    borderwidth=0,
    highlightthickness=0,
    highlightbackground=left_panel.cget("bg"),
    relief=tk.FLAT,
    activebackground=left_panel.cget("bg"),
    cursor="hand2",
)
button.pack(expand=True, pady=(8, 8))
if cookie_photo:
    button.image = cookie_photo  # Keep a reference so the image doesn't get garbage collected
button.bind("<Button-3>", on_cookie_right_click, add="+")
_refresh_cookie_button_background()
ensure_effects_canvas()

bottom_controls_dock = tk.Frame(left_panel, bg=left_panel.cget("bg"), borderwidth=0, highlightthickness=0)
bottom_controls_dock.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=(0, 10))

bottom_controls_row = tk.Frame(bottom_controls_dock, bg=left_panel.cget("bg"), borderwidth=0, highlightthickness=0)
bottom_controls_row.pack(side=tk.BOTTOM, fill=tk.X, anchor="s")

quick_actions_card = tk.Frame(bottom_controls_row, bg=left_panel.cget("bg"), borderwidth=0, highlightthickness=0)
quick_actions_card.pack(side=tk.LEFT, anchor="sw")

actions_label = tk.Label(
    quick_actions_card,
    text=QUICK_ACTION_HINT_TEXT,
    font=("Segoe UI", 8),
    fg=UI_TEXT_MUTED,
    bg=left_panel.cget("bg"),
    anchor="w",
    justify=tk.LEFT,
)
actions_label.pack(anchor="w", padx=8, pady=(0, 2))

actions_row_1 = tk.Frame(quick_actions_card, bg=left_panel.cget("bg"))
actions_row_1.pack(pady=1, padx=8, anchor="w")

shop_button = tk.Button(actions_row_1, text="Song Shop", command=open_shop, fg="black", width=QUICK_ACTION_BUTTON_WIDTH)
shop_button.pack(side=tk.LEFT, padx=(0, 3))
style_action_button(shop_button, normal_bg="#7dd3fc", hover_bg="#38bdf8")

skin_shop_button = tk.Button(actions_row_1, text="Skin Shop", command=open_skin_shop, fg="black", width=QUICK_ACTION_BUTTON_WIDTH)
skin_shop_button.pack(side=tk.LEFT, padx=(0, 3))
style_action_button(skin_shop_button, normal_bg="#f9a8d4", hover_bg="#f472b6")

settings_button = tk.Button(actions_row_1, text="Settings", command=open_settings, fg="black", width=QUICK_ACTION_BUTTON_WIDTH)
settings_button.pack(side=tk.LEFT, padx=(0, 3))
style_action_button(settings_button, normal_bg="#c7d2fe", hover_bg="#a5b4fc")

leaderboard_button = tk.Button(actions_row_1, text="Leaderboard", command=open_playfab_leaderboard, fg="black", width=QUICK_ACTION_BUTTON_WIDTH)
leaderboard_button.pack(side=tk.LEFT, padx=(0, 3))
style_action_button(leaderboard_button, normal_bg="#ddd6fe", hover_bg="#c4b5fd")

chrono_shop_button = tk.Button(actions_row_1, text="Chrono Shop", command=open_chrono_shard_shop, fg="black", width=QUICK_ACTION_BUTTON_WIDTH)
chrono_shop_button.pack_forget()
style_action_button(chrono_shop_button, normal_bg="#e9d5ff", hover_bg="#d8b4fe")

actions_row_2 = tk.Frame(quick_actions_card, bg=left_panel.cget("bg"))
actions_row_2.pack(pady=1, padx=8, anchor="w")

merchant_amount_label = tk.Label(
    quick_actions_card,
    text="Merchant Wager",
    font=("Segoe UI", 9, "bold"),
    bg=left_panel.cget("bg"),
    fg=UI_TEXT_PRIMARY,
)
merchant_amount_label.pack_forget()

merchant_amount_entry = tk.Entry(quick_actions_card, width=16, justify="center", relief=tk.FLAT, highlightthickness=1, highlightbackground=UI_BORDER)
merchant_amount_entry.pack_forget()
merchant_amount_entry.bind("<Return>", on_merchant_bet_submit)

merchant_amount_hint_label = tk.Label(
    quick_actions_card,
    text=MERCHANT_WAGER_HINT_TEXT,
    font=("Segoe UI", 8),
    fg=UI_TEXT_MUTED,
    bg=left_panel.cget("bg"),
)
merchant_amount_hint_label.pack_forget()

merchant_odds_label = tk.Label(
    quick_actions_card,
    text="",
    font=("Segoe UI", 8),
    fg=UI_TEXT_MUTED,
    bg=left_panel.cget("bg")
)
merchant_odds_label.pack_forget()

merchant_quickbet_frame = tk.Frame(quick_actions_card, bg=left_panel.cget("bg"))
merchant_quickbet_frame.pack_forget()

merchant_bet_10_button = tk.Button(
    merchant_quickbet_frame,
    text="10%",
    width=6,
    command=lambda: set_merchant_bet_fraction(0.10),
    fg="black",
)
merchant_bet_10_button.pack(side=tk.LEFT, padx=(0, 4))
style_action_button(merchant_bet_10_button, normal_bg="#ffe0b2", hover_bg="#ffcc80")

merchant_bet_25_button = tk.Button(
    merchant_quickbet_frame,
    text="25%",
    width=6,
    command=lambda: set_merchant_bet_fraction(0.25),
    fg="black",
)
merchant_bet_25_button.pack(side=tk.LEFT, padx=(0, 4))
style_action_button(merchant_bet_25_button, normal_bg="#ffe0b2", hover_bg="#ffcc80")

merchant_bet_50_button = tk.Button(
    merchant_quickbet_frame,
    text="50%",
    width=6,
    command=lambda: set_merchant_bet_fraction(0.50),
    fg="black",
)
merchant_bet_50_button.pack(side=tk.LEFT, padx=(0, 4))
style_action_button(merchant_bet_50_button, normal_bg="#ffe0b2", hover_bg="#ffcc80")

merchant_bet_all_button = tk.Button(
    merchant_quickbet_frame,
    text="ALL-IN",
    width=7,
    command=lambda: set_merchant_bet_fraction(1.0),
    fg="black",
)
merchant_bet_all_button.pack(side=tk.LEFT)
style_action_button(merchant_bet_all_button, normal_bg="#ffccbc", hover_bg="#ffab91")

merchant_button = tk.Button(
    quick_actions_card,
    text="Merchant: Roll Bet",
    command=merchant_double_or_nothing,
    bg="orange",
    fg="black"
)
merchant_button.pack_forget()
style_action_button(merchant_button, normal_bg="#ffcc80", hover_bg="#ffb74d")

achievement_button = tk.Button(actions_row_2, text="Achievements", command=open_achievements, fg="black", width=QUICK_ACTION_BUTTON_WIDTH)
achievement_button.pack(side=tk.LEFT, padx=(0, 3))
style_action_button(achievement_button, normal_bg="#fde68a", hover_bg="#fcd34d")

credits_button = tk.Button(actions_row_2, text="Credits", command=open_credits, fg="black", width=QUICK_ACTION_BUTTON_WIDTH)
credits_button.pack(side=tk.LEFT, padx=(0, 3))
style_action_button(credits_button, normal_bg="#fed7aa", hover_bg="#fdba74")

event_button = tk.Button(actions_row_2, text="Events", command=open_event_window, fg="black", width=QUICK_ACTION_BUTTON_WIDTH)
event_button.pack(side=tk.LEFT, padx=(0, 3))
style_action_button(event_button, normal_bg="#e9d5ff", hover_bg="#d8b4fe")

dimensions_button = tk.Button(actions_row_2, text="Dimensions", command=open_dimensions_menu, fg="black", width=QUICK_ACTION_BUTTON_WIDTH)
dimensions_button.pack(side=tk.LEFT, padx=(0, 3))
style_action_button(dimensions_button, normal_bg="#bfdbfe", hover_bg="#93c5fd")

prestige_frame = tk.Frame(actions_row_2, bg=left_panel.cget("bg"))
prestige_frame.pack(side=tk.LEFT, padx=(0, 0))
prestige_button = tk.Button(prestige_frame, text="Prestige", command=open_prestige_menu, width=QUICK_ACTION_BUTTON_WIDTH, bg="#c4b5fd")
prestige_button.pack(side=tk.LEFT, padx=(0, 0))
style_action_button(prestige_button, normal_bg="#c4b5fd", hover_bg="#a78bfa")
prestige_status_label = None
apply_quick_actions_transparency()
_apply_quick_actions_responsive_layout()

# Compact volume control (bottom-left)
volume_style = ttk.Style(root)
volume_style.configure("VolumeTitle.TLabel", font=("Segoe UI", 9))
volume_style.configure("VolumeValue.TLabel", font=("Segoe UI", 9, "bold"))

volume_container = tk.Frame(bottom_controls_row, bg=left_panel.cget("bg"), borderwidth=0, highlightthickness=0)
volume_container.pack(side=tk.RIGHT, anchor="se", padx=(12, 2), pady=(0, 6))

volume_card = ttk.Frame(volume_container, padding=(10, 6))
volume_card.pack(side=tk.RIGHT, anchor="se")

volume_header = ttk.Frame(volume_card)
volume_header.pack(fill=tk.X, pady=(0, 2))

volume_label = ttk.Label(volume_header, text="Music", style="VolumeTitle.TLabel")
volume_label.pack(side=tk.LEFT)

volume_value_var = tk.StringVar(value="70%")
volume_value_label = ttk.Label(volume_header, textvariable=volume_value_var, style="VolumeValue.TLabel")
volume_value_label.pack(side=tk.RIGHT)

def on_volume_slider_change(value):
    change_volume(value)
    try:
        volume_value_var.set(f"{int(round(float(value)))}%")
    except Exception:
        volume_value_var.set("0%")
    schedule_save(900)

volume_slider = ttk.Scale(
    volume_card,
    from_=0,
    to=100,
    orient=tk.HORIZONTAL,
    command=on_volume_slider_change,
    length=140
)
volume_slider.set(volume_percent)
volume_slider.pack(fill=tk.X)
on_volume_slider_change(volume_percent)

save_status_label = tk.Label(
    volume_container,
    textvariable=save_status_var,
    font=("Segoe UI", 8, "bold"),
    fg=UI_TEXT_MUTED,
    bg=left_panel.cget("bg"),
    anchor="e",
)
save_status_label.pack(side=tk.RIGHT, anchor="se", pady=(3, 0), padx=(0, 2))
refresh_root_backdrop(force=True)
schedule_faux_transparent_refresh(force=True)

build_upgrade_icons()
build_building_icons()
build_status_ui_icons()

# Right-side scrollable upgrades panel
shop_sidebar_header = tk.Frame(right_panel, bg=right_panel.cget("bg"), borderwidth=0, highlightthickness=0)
shop_sidebar_header.pack(fill=tk.X, padx=4, pady=(4, 2))
shop_sidebar_toggle_button = tk.Button(
    shop_sidebar_header,
    text="Shop «",
    width=8,
    command=lambda: toggle_shop_sidebar(persist=True, announce=True),
)
shop_sidebar_toggle_button.pack(side=tk.RIGHT)
style_action_button(shop_sidebar_toggle_button, normal_bg="#e2e8f0", hover_bg="#cbd5e1")

upgrades_canvas = tk.Canvas(right_panel, bg=right_panel.cget("bg"), highlightthickness=0, borderwidth=0)
upgrades_scrollbar = tk.Scrollbar(right_panel, orient="vertical", command=upgrades_canvas.yview)
upgrades_content_frame = tk.Frame(upgrades_canvas, bg=right_panel.cget("bg"), borderwidth=0, highlightthickness=0)
upgrades_canvas_window = upgrades_canvas.create_window((0, 0), window=upgrades_content_frame, anchor="nw")
upgrades_canvas.configure(yscrollcommand=upgrades_scrollbar.set)
upgrades_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
upgrades_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

def on_upgrades_content_configure(_event=None):
    try:
        upgrades_canvas.configure(scrollregion=upgrades_canvas.bbox("all"))
    except Exception:
        pass

def on_upgrades_canvas_configure(event=None):
    if event is None:
        return
    try:
        upgrades_canvas.itemconfigure(upgrades_canvas_window, width=event.width)
    except Exception:
        pass
    refresh_responsive_wraps()

def on_upgrades_mousewheel(event):
    steps = _mousewheel_steps_from_event(event)
    if steps != 0:
        upgrades_canvas.yview_scroll(steps, "units")
        return "break"
    return None

upgrades_content_frame.bind("<Configure>", on_upgrades_content_configure)
upgrades_canvas.bind("<Configure>", on_upgrades_canvas_configure)
upgrades_canvas.bind("<Enter>", lambda _event: upgrades_canvas.bind_all("<MouseWheel>", on_upgrades_mousewheel))
upgrades_canvas.bind("<Leave>", lambda _event: upgrades_canvas.unbind_all("<MouseWheel>"))
right_panel.bind("<Configure>", refresh_responsive_wraps, add="+")

def rebuild_economy_panel():
    global upgrades_title
    global economy_section_labels
    global buy_mode_selector_card, buy_mode_status_label
    global economy_building_order, economy_upgrade_order
    global economy_pinned_layout_signature
    global buildings_header_label, upgrades_header_label
    global click_upgrade_info_label, click_upgrade_buy_button
    global offline_upgrade_info_label, offline_upgrade_buy_button
    global crit_chance_upgrade_info_label, crit_chance_upgrade_buy_button
    global crit_power_upgrade_info_label, crit_power_upgrade_buy_button
    global xp_boost_upgrade_info_label, xp_boost_upgrade_buy_button

    for child in upgrades_content_frame.winfo_children():
        child.destroy()
    building_info_labels.clear()
    building_buy_buttons.clear()
    economy_upgrade_info_labels.clear()
    economy_upgrade_buy_buttons.clear()
    economy_item_frames.clear()
    economy_pin_buttons.clear()
    economy_pinned_layout_signature = None
    economy_building_order = []
    economy_upgrade_order = []
    economy_section_labels = []
    buy_mode_buttons.clear()

    panel_bg = ECONOMY_PANEL_BG
    row_bg = ECONOMY_CARD_BG
    upgrades_content_frame.config(bg=panel_bg)
    upgrades_title = None

    buy_mode_selector_card = tk.Frame(
        upgrades_content_frame,
        bg="#e0ecff",
        relief=tk.FLAT,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground="#bfdbfe",
    )
    buy_mode_selector_card.pack(fill=tk.X, padx=10, pady=(10, 4))

    buy_mode_header = tk.Frame(buy_mode_selector_card, bg="#e0ecff")
    buy_mode_header.pack(fill=tk.X, padx=8, pady=(7, 4))

    tk.Label(
        buy_mode_header,
        text="Buy Mode",
        font=("Segoe UI", 9, "bold"),
        fg="#1e3a8a",
        bg="#e0ecff",
    ).pack(side=tk.LEFT)

    buy_mode_status_label = tk.Label(
        buy_mode_header,
        textvariable=buy_mode_status_var,
        font=("Segoe UI", 9),
        fg="#1d4ed8",
        bg="#e0ecff",
        anchor="e",
    )
    buy_mode_status_label.pack(side=tk.RIGHT)

    buy_mode_row = tk.Frame(buy_mode_selector_card, bg="#e0ecff")
    buy_mode_row.pack(fill=tk.X, padx=8, pady=(0, 4))
    for mode_key in BUY_MODE_ORDER:
        mode_btn = tk.Button(
            buy_mode_row,
            text=BUY_MODE_LABELS.get(mode_key, mode_key),
            command=lambda mk=mode_key: set_buy_mode(mk, announce=True, refresh_ui=True, persist=True),
            width=6,
            relief=tk.FLAT,
            borderwidth=1,
            highlightthickness=1,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
            padx=6,
            pady=3,
        )
        mode_btn.pack(side=tk.LEFT, padx=(0, 4), pady=(0, 2))
        _bind_buy_mode_button_hover(mode_btn, mode_key)
        buy_mode_buttons[mode_key] = mode_btn

    tk.Frame(buy_mode_selector_card, bg="#e0ecff", height=4).pack(fill=tk.X)
    _set_buy_mode_status_text(buy_mode)
    _refresh_buy_mode_selector_visuals()

    buildings_header = tk.Label(
        upgrades_content_frame,
        text="Buildings",
        font=("Segoe UI", 10, "bold"),
        fg=UI_TEXT_MUTED,
        bg=panel_bg,
        anchor="w",
    )
    buildings_header.pack(fill=tk.X, padx=12, pady=(12, 4))
    buildings_header_label = buildings_header
    economy_section_labels.append(buildings_header)

    for building in economy_engine.config.buildings:
        b_id = building["id"]
        display_name = get_building_display_name(b_id, fallback_name=building.get("name", b_id))
        economy_building_order.append(b_id)
        row = tk.Frame(
            upgrades_content_frame,
            bg=row_bg,
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=UI_BORDER,
        )
        row.pack(fill=tk.X, padx=10, pady=6)
        info = tk.Label(
            row,
            text="",
            justify=tk.LEFT,
            anchor="w",
            bg=row_bg,
            fg=UI_TEXT_PRIMARY,
            font=("Segoe UI", 9),
        )
        info.pack(fill=tk.X, padx=(8, 38), pady=(8, 4))
        pin_btn = tk.Button(
            row,
            text="☆",
            command=lambda bid=b_id: toggle_purchase_pin("building", bid),
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=1,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
            padx=5,
            pady=1,
        )
        pin_btn.place(relx=1.0, x=-8, y=8, anchor="ne")
        btn = tk.Button(row, text=f"Buy {display_name}", command=lambda bid=b_id: buy_building(bid))
        style_economy_button(btn)
        apply_building_button_icon(btn, b_id)
        btn.pack(fill=tk.X, padx=8, pady=(0, 8))
        bind_economy_row_hover(row)

        item_key = _purchase_key("building", b_id)
        economy_item_frames[item_key] = row
        economy_pin_buttons[item_key] = pin_btn
        building_info_labels[b_id] = info
        building_buy_buttons[b_id] = btn

    upgrades_header = tk.Label(
        upgrades_content_frame,
        text="Upgrades",
        font=("Segoe UI", 10, "bold"),
        fg=UI_TEXT_MUTED,
        bg=panel_bg,
        anchor="w",
    )
    upgrades_header.pack(fill=tk.X, padx=12, pady=(8, 4))
    upgrades_header_label = upgrades_header
    economy_section_labels.append(upgrades_header)

    icon_by_upgrade = {
        "click_power": "click",
        "crit_chance": "crit_chance",
        "crit_power": "crit_power",
        "xp_boost": "xp_boost",
    }
    for up_id in ("click_power", "crit_chance", "crit_power", "xp_boost"):
        economy_upgrade_order.append(up_id)
        row = tk.Frame(
            upgrades_content_frame,
            bg=row_bg,
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=UI_BORDER,
        )
        row.pack(fill=tk.X, padx=10, pady=6)
        info = tk.Label(
            row,
            text="",
            justify=tk.LEFT,
            anchor="w",
            bg=row_bg,
            fg=UI_TEXT_PRIMARY,
            font=("Segoe UI", 9),
        )
        info.pack(fill=tk.X, padx=(8, 38), pady=(8, 4))
        pin_btn = tk.Button(
            row,
            text="☆",
            command=lambda uid=up_id: toggle_purchase_pin("upgrade", uid),
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=1,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
            padx=5,
            pady=1,
        )
        pin_btn.place(relx=1.0, x=-8, y=8, anchor="ne")
        btn = tk.Button(
            row,
            text=f"Buy {_upgrade_name(up_id)}",
            command=lambda uid=up_id: buy_upgrade_by_id(uid),
        )
        style_economy_button(btn)
        apply_upgrade_button_icon(btn, icon_by_upgrade.get(up_id, "click"))
        btn.pack(fill=tk.X, padx=8, pady=(0, 8))
        bind_economy_row_hover(row)

        item_key = _purchase_key("upgrade", up_id)
        economy_item_frames[item_key] = row
        economy_pin_buttons[item_key] = pin_btn
        economy_upgrade_info_labels[up_id] = info
        economy_upgrade_buy_buttons[up_id] = btn

    # Legacy references retained for compatibility with existing helper code.
    click_upgrade_info_label = economy_upgrade_info_labels.get("click_power")
    click_upgrade_buy_button = economy_upgrade_buy_buttons.get("click_power")
    offline_upgrade_info_label = building_info_labels.get("cursor")
    offline_upgrade_buy_button = building_buy_buttons.get("cursor")
    crit_chance_upgrade_info_label = economy_upgrade_info_labels.get("crit_chance")
    crit_chance_upgrade_buy_button = economy_upgrade_buy_buttons.get("crit_chance")
    crit_power_upgrade_info_label = economy_upgrade_info_labels.get("crit_power")
    crit_power_upgrade_buy_button = economy_upgrade_buy_buttons.get("crit_power")
    xp_boost_upgrade_info_label = economy_upgrade_info_labels.get("xp_boost")
    xp_boost_upgrade_buy_button = economy_upgrade_buy_buttons.get("xp_boost")

    pinned_purchase_keys.intersection_update(_valid_purchase_keys())
    refresh_pinned_purchase_layout()


rebuild_economy_panel()
_apply_shop_sidebar_layout(force=True)
_apply_compact_ui_layout(force=True)

refresh_upgrades_panel_theme(current_background and BACKGROUNDS.get(current_background, {}).get("color", root.cget("bg")))
update_xp_bar()
update_display(force_panel_refresh=True)
try:
    root.after(550, show_pending_offline_summary)
except Exception:
    pass
try:
    root.after(80, _recenter_window_y_only)
    root.after(220, _recenter_window_y_only)
except Exception:
    pass
left_panel.bind("<Configure>", queue_background_resize_refresh)
left_panel.bind("<Configure>", refresh_responsive_wraps, add="+")

def _shortcut_uses_text_input(event=None):
    target = None
    try:
        target = event.widget if event is not None else root.focus_get()
    except Exception:
        target = None
    return _widget_accepts_text_input(target)


def _handle_shortcut_save(_event=None):
    try:
        save_game()
        notify("Saved progress.", dedupe_key="shortcut_save", ttl_sec=2.0)
    except Exception as exc:
        notify(f"Save failed: {exc}", dedupe_key="shortcut_save_error", ttl_sec=2.0, critical=True)
    return "break"


def _handle_shortcut_open_settings(event=None):
    if _shortcut_uses_text_input(event):
        return None
    try:
        open_settings()
    except Exception:
        pass
    return "break"


def _handle_shortcut_open_leaderboard(event=None):
    if _shortcut_uses_text_input(event):
        return None
    try:
        open_playfab_leaderboard()
    except Exception:
        pass
    return "break"


def _handle_shortcut_focus_cookie(event=None):
    if _shortcut_uses_text_input(event):
        return None
    try:
        if button is not None and button.winfo_exists():
            button.focus_set()
    except Exception:
        pass
    return "break"


def _handle_shortcut_toggle_compact_ui(event=None):
    if _shortcut_uses_text_input(event):
        return None
    try:
        toggle_compact_ui(persist=True, announce=True)
    except Exception:
        pass
    return "break"


def _handle_shortcut_toggle_shop_sidebar(event=None):
    if _shortcut_uses_text_input(event):
        return None
    try:
        toggle_shop_sidebar(persist=True, announce=True)
    except Exception:
        pass
    return "break"


root.bind_all("<Control-s>", _handle_shortcut_save, add="+")
root.bind_all("<Control-comma>", _handle_shortcut_open_settings, add="+")
root.bind_all("<Control-l>", _handle_shortcut_open_leaderboard, add="+")
root.bind_all("<F6>", _handle_shortcut_focus_cookie, add="+")
root.bind_all("<F7>", _handle_shortcut_toggle_compact_ui, add="+")
root.bind_all("<F8>", _handle_shortcut_toggle_shop_sidebar, add="+")

# Start autosave and ensure save on close
try:
    autosave()
except Exception:
    pass

try:
    cps_tick()
except Exception:
    pass

try:
    start_cps_aux_lanes()
except Exception:
    pass

if SMOKE_LOOP_MODE:
    try:
        smoke_loop_timeout_job = root.after(SMOKE_LOOP_TIMEOUT_MS, _on_smoke_loop_timeout)
    except Exception:
        smoke_loop_timeout_job = None
else:
    try:
        schedule_merchant_event()
    except Exception:
        pass

    try:
        schedule_random_event()
    except Exception:
        pass

    try:
        schedule_rift_event()
    except Exception:
        pass

    try:
        schedule_playfab_auto_sync(PLAYFAB_AUTO_SYNC_INITIAL_DELAY_MS)
    except Exception:
        pass

    try:
        root.after(DAILY_REWARD_STARTUP_DELAY_MS, run_daily_reward_startup_check)
    except Exception:
        pass

    if AUTO_UPDATE_ENABLED:
        try:
            root.after(1200, run_mandatory_startup_update_check)
        except Exception:
            pass

        try:
            schedule_auto_update_check(AUTO_UPDATE_STARTUP_DELAY_MS)
        except Exception:
            pass

def on_closing():
    global merchant_spawn_job, merchant_timeout_job, random_event_job, rift_event_job, rift_event_next_due_ts, playfab_auto_sync_job
    global auto_update_poll_job, auto_update_forced_install_job
    global vfx_tick_job, ambient_spawn_job, xp_pulse_job, xp_bar_anim_job, smoke_loop_timeout_job
    global upgrade_beacon_job, merchant_pulse_job, background_parallax_job, cookie_squish_job
    global ui_panel_refresh_job, scheduled_save_job, achievement_check_job, achievement_toast_job
    global click_ui_refresh_job, cookie_counter_fast_job, music_playlist_job, playtime_counter_job
    global cps_logic_tick_job, cps_dirty_flush_job, cps_status_heartbeat_job
    global community_event_window, community_event_poll_job
    try:
        if merchant_spawn_job is not None:
            root.after_cancel(merchant_spawn_job)
    except Exception:
        pass
    try:
        if merchant_timeout_job is not None:
            root.after_cancel(merchant_timeout_job)
    except Exception:
        pass
    try:
        if random_event_job is not None:
            root.after_cancel(random_event_job)
    except Exception:
        pass
    random_event_job = None
    try:
        if rift_event_job is not None:
            root.after_cancel(rift_event_job)
    except Exception:
        pass
    rift_event_job = None
    rift_event_next_due_ts = 0.0
    try:
        if playfab_auto_sync_job is not None:
            root.after_cancel(playfab_auto_sync_job)
    except Exception:
        pass
    playfab_auto_sync_job = None
    for job_name in (
        "vfx_tick_job",
        "ambient_spawn_job",
        "xp_pulse_job",
        "xp_bar_anim_job",
        "upgrade_beacon_job",
        "merchant_pulse_job",
        "background_parallax_job",
        "cookie_squish_job",
        "ui_panel_refresh_job",
        "scheduled_save_job",
        "achievement_check_job",
        "achievement_toast_job",
        "click_ui_refresh_job",
        "cookie_counter_fast_job",
        "music_playlist_job",
        "playtime_counter_job",
        "cps_logic_tick_job",
        "cps_dirty_flush_job",
        "cps_status_heartbeat_job",
        "smoke_loop_timeout_job",
        "auto_update_poll_job",
        "auto_update_forced_install_job",
    ):
        job_id = globals().get(job_name)
        try:
            if job_id is not None:
                root.after_cancel(job_id)
        except Exception:
            pass
        globals()[job_name] = None
    _destroy_achievement_toast()
    achievement_toast_queue.clear()
    _destroy_level_up_overlay()
    level_up_overlay_queue.clear()
    try:
        if community_event_poll_job is not None and isinstance(community_event_poll_job, dict):
            job_id = community_event_poll_job.get("id")
            if job_id is not None and community_event_window is not None and community_event_window.winfo_exists():
                community_event_window.after_cancel(job_id)
    except Exception:
        pass
    community_event_poll_job = None
    try:
        if community_event_window is not None and community_event_window.winfo_exists():
            community_event_window.destroy()
    except Exception:
        pass
    community_event_window = None
    _log_ui_health_summary(reason="wm_close")
    save_game()
    root.destroy()

root.protocol("WM_DELETE_WINDOW", on_closing)

root.mainloop()
