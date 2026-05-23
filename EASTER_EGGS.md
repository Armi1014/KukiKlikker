# Kuki Klikker Easter Egg Tracker

This file tracks hidden/surprise content so it is easy to maintain and test.

## Rules
- Add new entries here when you add hidden content.
- Keep trigger logic and reward text in sync with `main.py`.
- If an easter egg uses randomness, include the exact chance and when the roll happens.

## Registry

| ID | Type | Player-facing name | Trigger | Reward/Effect | Notes |
|---|---|---|---|---|---|
| `secret_song_rostas` | Secret shop item | `Secret!!!` song | Song reveal roll in Song Shop (`_maybe_reveal_secret_song`) | Song becomes visible in Song Shop, player gets a notification | Reveal chance: `2%` per Song Shop open (`SECRET_SONG_APPEAR_CHANCE`). |
| `nagyapa_blessing` | Conditional hidden event | `Nagyapa's Blessing` | Added to random event pool only when Nagyapa set is equipped and blessing is not active (`has_nagyapa_set_equipped` + `not is_nagyapa_blessing_active`) | Temporary `+25%` cookie gain bonus | Trigger path: `trigger_random_event` -> `trigger_nagyapa_blessing_event`. |

## Entry Template

Use this format for new additions:

| ID | Type | Player-facing name | Trigger | Reward/Effect | Notes |
|---|---|---|---|---|---|
| `your_id` | Secret/Hidden | Name shown to player | Exact trigger path/function | What player gets | Version/chance/persistence notes |
