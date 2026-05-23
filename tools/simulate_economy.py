#!/usr/bin/env python3
import argparse
import csv
import json
import math
import os
import random
import sys
import statistics
from collections import Counter, defaultdict

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from economy import PlayerEconomyState, load_economy_engine


def _weighted_pick(items, rng):
    total = sum(max(0.0, item["weight"]) for item in items)
    if total <= 0:
        return rng.choice(items)
    roll = rng.random() * total
    running = 0.0
    for item in items:
        running += max(0.0, item["weight"])
        if running >= roll:
            return item
    return items[-1]


def _simulate_seed(engine, seed, hours, click_rate):
    rng = random.Random(seed)
    duration = int(hours * 3600)
    state = engine.default_player_state()
    state.cookies = 0.0
    state.lifetime_cookies = 0.0

    time_series = []
    purchase_intervals = []
    purchase_counts = Counter()
    contribution_samples = defaultdict(list)
    prestige_events = []

    passive_buffer = 0.0
    last_purchase_time = 0
    last_prestige_time = -10**9

    for t in range(duration + 1):
        passive = engine.total_passive_cps(state)
        passive_buffer += passive
        passive_gain = int(passive_buffer)
        if passive_gain > 0:
            passive_buffer -= passive_gain
            state.cookies += passive_gain
            state.lifetime_cookies += passive_gain

        crit_chance = engine.crit_chance(state)
        crit_mult = engine.crit_multiplier(state)
        click_base = engine.click_value(state)
        click_gain = 0
        clicks_this_second = max(0, int(round(click_rate)))
        for _ in range(clicks_this_second):
            if rng.random() < crit_chance:
                click_gain += int(max(1, round(click_base * crit_mult)))
            else:
                click_gain += int(max(1, round(click_base)))
        if click_gain > 0:
            state.cookies += click_gain
            state.lifetime_cookies += click_gain

        options = []
        eq_cps = engine.total_equivalent_cps(state, clicks_per_second=click_rate)

        for b in engine.config.buildings:
            b_id = b["id"]
            if not engine.building_unlocked(state, b_id):
                continue
            owned = state.buildings.get(b_id, 0)
            cost = engine.next_building_cost(b_id, owned)
            if cost > state.cookies:
                continue
            delta = engine.building_delta_cps(state, b_id)
            payback = engine.payback_seconds(cost, delta)
            options.append(
                {
                    "kind": "building",
                    "id": b_id,
                    "cost": cost,
                    "delta": delta,
                    "payback": payback,
                    "weight": 1.0 / max(1.0, payback),
                }
            )

        upgrade_levels = {
            "click_power": state.click_upgrade_level,
            "crit_chance": state.crit_chance_level,
            "crit_power": state.crit_power_level,
            "xp_boost": state.xp_boost_level,
        }
        for up_id, level in upgrade_levels.items():
            if level >= engine.upgrade_max_level(up_id):
                continue
            cost = engine.next_upgrade_cost(up_id, level)
            if cost > state.cookies:
                continue
            delta = engine.upgrade_delta_cps_equivalent(
                state,
                up_id,
                clicks_per_second=click_rate,
            )
            if up_id == "xp_boost":
                # Small utility floor so XP upgrades can still appear in mixed choices.
                delta = max(delta, eq_cps * 0.008)
            payback = engine.payback_seconds(cost, delta)
            options.append(
                {
                    "kind": "upgrade",
                    "id": up_id,
                    "cost": cost,
                    "delta": delta,
                    "payback": payback,
                    "weight": 1.0 / max(1.0, payback),
                }
            )

        if options:
            finite = [o for o in options if math.isfinite(o["payback"])]
            ranked = sorted(finite, key=lambda item: item["payback"])
            top = ranked[:3] if ranked else []
            if top:
                chosen = _weighted_pick(top, rng)
                state.cookies -= chosen["cost"]
                if chosen["kind"] == "building":
                    state.buildings[chosen["id"]] = state.buildings.get(chosen["id"], 0) + 1
                elif chosen["id"] == "click_power":
                    state.click_upgrade_level += 1
                elif chosen["id"] == "crit_chance":
                    state.crit_chance_level += 1
                elif chosen["id"] == "crit_power":
                    state.crit_power_level += 1
                elif chosen["id"] == "xp_boost":
                    state.xp_boost_level += 1

                purchase_counts[f'{chosen["kind"]}:{chosen["id"]}'] += 1
                purchase_intervals.append(max(0, t - last_purchase_time))
                last_purchase_time = t

        projection = engine.projected_prestige_gain(state)
        should_prestige = (
            projection["recommended_now"]
            and projection["gain_points"] > 0
            and (t - last_prestige_time) >= 600
        )
        if should_prestige:
            prestige_events.append(
                {
                    "time_sec": t,
                    "gain_points": projection["gain_points"],
                    "gain_factor": projection["gain_factor"],
                }
            )
            state = engine.apply_prestige_reset(state)
            last_prestige_time = t
            passive_buffer = 0.0

        if t % 30 == 0:
            per_tier = {b["id"]: engine.building_output(state, b["id"]) for b in engine.config.buildings}
            total_raw = sum(per_tier.values())
            for b_id, output in per_tier.items():
                contribution_samples[b_id].append(0.0 if total_raw <= 0 else output / total_raw)

            time_series.append(
                {
                    "time_sec": t,
                    "cookies": int(state.cookies),
                    "lifetime_cookies": int(state.lifetime_cookies),
                    "passive_cps": round(engine.total_passive_cps(state), 4),
                    "expected_click_value": round(engine.expected_click_value(state), 4),
                    "click_upgrade_level": state.click_upgrade_level,
                    "crit_chance_level": state.crit_chance_level,
                    "crit_power_level": state.crit_power_level,
                    "xp_boost_level": state.xp_boost_level,
                    "prestige_points": state.prestige_points,
                    "prestige_resets": state.prestige_resets,
                }
            )

    median_interval = statistics.median(purchase_intervals) if purchase_intervals else float("inf")
    dominant_item = None
    dominant_share = 0.0
    if purchase_counts:
        total_buys = sum(purchase_counts.values())
        dominant_item, dominant_count = purchase_counts.most_common(1)[0]
        dominant_share = dominant_count / max(1, total_buys)

    cps_dominance = {}
    for b_id, shares in contribution_samples.items():
        if not shares:
            cps_dominance[b_id] = 0.0
            continue
        above = sum(1 for v in shares if v >= 0.70)
        cps_dominance[b_id] = above / len(shares)

    return {
        "seed": seed,
        "time_series": time_series,
        "purchase_intervals": purchase_intervals,
        "purchase_counts": dict(purchase_counts),
        "prestige_events": prestige_events,
        "summary": {
            "seed": seed,
            "hours": hours,
            "median_time_to_purchase_sec": median_interval,
            "dominant_purchase_item": dominant_item,
            "dominant_purchase_share": dominant_share,
            "dominance_fraction_over_70pct_by_tier": cps_dominance,
            "final_cookies": int(state.cookies),
            "final_lifetime_cookies": int(state.lifetime_cookies),
            "final_prestige_points": int(state.prestige_points),
            "total_purchases": int(sum(purchase_counts.values())),
        },
    }


def _write_seed_csv(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _create_text_summary(all_summaries):
    lines = []
    lines.append("Economy Simulation Summary")
    lines.append("")
    for item in all_summaries:
        median = item["median_time_to_purchase_sec"]
        lines.append(
            (
                f"Seed {item['seed']}: median purchase interval={median:.1f}s, "
                f"final lifetime={item['final_lifetime_cookies']:,}, "
                f"prestige={item['final_prestige_points']}, total purchases={item['total_purchases']}"
            )
        )
        if item["dominant_purchase_item"]:
            lines.append(
                f"  Dominant purchase: {item['dominant_purchase_item']} "
                f"({item['dominant_purchase_share'] * 100:.1f}%)"
            )
    lines.append("")
    if all_summaries:
        medians = [s["median_time_to_purchase_sec"] for s in all_summaries if math.isfinite(s["median_time_to_purchase_sec"])]
        if medians:
            global_median = statistics.median(medians)
            lines.append(f"Global median purchase interval: {global_median:.1f}s")
            if global_median > 1200:
                lines.append("Warning: stalls detected (median purchase interval above 20 minutes).")
        worst_dominance = 0.0
        worst_tier = None
        for s in all_summaries:
            for tier, fraction in s["dominance_fraction_over_70pct_by_tier"].items():
                if fraction > worst_dominance:
                    worst_dominance = fraction
                    worst_tier = tier
        lines.append(
            f"Longest dominance fraction (>70% share): {worst_tier or 'n/a'} at {worst_dominance * 100:.1f}% of samples"
        )
        if worst_dominance > 0.70:
            lines.append("Warning: one tier dominates CPS for long stretches.")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Simulate Kuki Klikker economy balancing.")
    parser.add_argument("--hours", type=float, default=6.0, help="Simulation horizon in hours.")
    parser.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3, 4], help="RNG seeds.")
    parser.add_argument("--click-rate", type=float, default=6.0, help="Average clicks per second.")
    parser.add_argument("--out", type=str, default="reports", help="Output directory.")
    args = parser.parse_args()

    engine = load_economy_engine()
    results = []
    summaries = []

    for seed in args.seeds:
        result = _simulate_seed(engine, seed=seed, hours=args.hours, click_rate=args.click_rate)
        results.append(result)
        summaries.append(result["summary"])

        csv_path = os.path.join(args.out, f"sim_seed_{seed}.csv")
        _write_seed_csv(csv_path, result["time_series"])

    os.makedirs(args.out, exist_ok=True)
    summary_json_path = os.path.join(args.out, "sim_summary.json")
    with open(summary_json_path, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "hours": args.hours,
                "seeds": args.seeds,
                "click_rate": args.click_rate,
                "summaries": summaries,
            },
            handle,
            indent=2,
        )

    summary_txt_path = os.path.join(args.out, "sim_summary.txt")
    with open(summary_txt_path, "w", encoding="utf-8") as handle:
        handle.write(_create_text_summary(summaries))

    print(f"Wrote reports to: {os.path.abspath(args.out)}")


if __name__ == "__main__":
    main()
