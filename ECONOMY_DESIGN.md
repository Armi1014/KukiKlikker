# Kuki Klikker Economy Design

## Goals
- Early game: purchases every ~2-15s.
- Mid game: purchases every ~20-120s.
- Late game: goals every ~3-20 minutes without hard stalls.
- Keep 2-4 viable purchases at most checkpoints.
- Avoid runaway inflation with softcaps and sink mechanics.

## Core Formulas
- Building cost:
  - `cost(n) = floor(base_cost * growth^n_owned)`
- Passive production:
  - `raw_passive = sum(owned_i * base_cps_i * milestone_multiplier_i)`
  - `passive_with_prestige = raw_passive * prestige_multiplier`
  - `passive_final = softcap(passive_with_prestige)`
- Click value:
  - `click_value = base_click * click_step^click_upgrade_level * prestige_multiplier`
- Crit expected value:
  - `EV_click = click_value * (1 + crit_chance * (crit_multiplier - 1))`
- Payback:
  - `payback = cost / delta_cps`
- Prestige points:
  - `pp = floor((lifetime_cookies / P0)^alpha)`
- Prestige multiplier:
  - `mult = 1 + (k * pp) / (1 + (pp / divisor)^curve_exponent)`

## Tier Baselines
| Tier | Base Cost | Growth | Base CPS | Unlock Lifetime |
|---|---:|---:|---:|---:|
| Cursor | 15 | 1.15 | 0.10 | 0 |
| Assistant | 100 | 1.15 | 1.00 | 75 |
| Oven | 1,100 | 1.15 | 8.00 | 800 |
| Bakery | 9,000 | 1.145 | 47.00 | 7,000 |
| Factory | 65,000 | 1.145 | 260.00 | 50,000 |
| Mine | 460,000 | 1.15 | 1,400.00 | 350,000 |
| Portal | 3,740,000 | 1.155 | 7,800.00 | 3,000,000 |
| Time Lab | 31,680,000 | 1.16 | 44,000.00 | 25,000,000 |

Milestones per building:
- At owned 10, 25, and 50: building output doubles each threshold.

## Upgrade Baselines
| Upgrade | Cost Formula | Effect | Max |
|---|---|---|---:|
| Click Power | `floor(30 * 1.32^level)` | click value `*1.18` per level | 60 |
| Crit Chance | `floor(600 * 1.20^level)` | +0.5% per level, base cap 35% (cap scales with Prestige level-cap bonus) | 56 |
| Crit Power | `floor(1100 * 1.22^level)` | +0.10 per level, softcap > x5 | 40 |
| XP Boost | `floor(900 * 1.19^level)` | +6% XP gain per level | 50 |

## Anti-Runaway Controls
- Passive CPS softcap:
  - start: `3,000,000`
  - exponent: `0.82`
- Crit power softcap:
  - full value up to `x5`
  - overflow multiplied by `0.45`
- Merchant sink:
  - win chance `47%` (house edge).

## Prestige Tuning
- `P0 = 250,000`
- `alpha = 0.55`
- `k = 0.08`
- `divisor = 75`
- `curve_exponent = 0.90`

Reset recommendation:
- Show as optimal when post-reset multiplier factor is between `1.5x` and `3.0x`.

## Tuning Knobs
- `base_cost`, `growth`, `base_cps` per building.
- Milestone thresholds and per-threshold multiplier.
- Upgrade `base_cost`, `growth`, `max_level`, and step.
- Prestige `P0`, `alpha`, `k`, `divisor`, `curve_exponent`.
- Passive and crit softcap thresholds.
- Merchant win probability.

## Validation Workflow
1. Run simulator for multiple seeds/hours.
2. Check purchase cadence bands and stall detection.
3. Check CPS contribution concentration (dominance >70%).
4. Check prestige recovery time.
5. Retune `economy_config.json` and rerun.
