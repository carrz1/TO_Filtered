"""Migrate legacy subset2_presets.json entries to the current S2 Explorer schema.

Presets saved by earlier versions of S2 Explorer no longer load as they were saved.
Two separate failure modes, both silent:

  1. Renamed or re-bucketed keys (age_range, month_range, distance_pills, dm_groups,
     tongue_tie, handicap). _p_list/_p_slider fall back to full-range defaults for any
     key they do not recognise, so the restriction simply vanishes.

  2. Changed semantics under an unchanged key name (headgear). The old filter matched
     substring flags against derived boolean columns; the current one matches the exact
     headgear combination string. _p_list drops values outside the current vocabulary.

The original values are still present in the JSON, merely unread, so the intent is
recoverable exactly rather than reconstructed from the preset name.

Dry run by default. Pass --apply to write, which takes a timestamped backup first.
"""

import argparse
import json
import logging
import re
import shutil
from datetime import datetime
from pathlib import Path

NEWTON_ROOT = Path("E:/racing/AI/GitHub/HRB_dbase_NEWTON")
PRESETS_FILE = NEWTON_ROOT / "subset2_presets.json"

MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

HEADGEAR_VOCABULARY = ["Blnk", "Blnk Eye", "Blnk Eye TT", "Blnk TT", "CkPc", "CkPc TT",
                       "Eye", "Eye TT", "H+B", "H+B TT", "Hood", "Hood TT", "NONE",
                       "TT", "Vsor", "Vsor TT"]

FLAT_AW_TYPES = [
    "Claimer", "Handicap", "Handicap Claimer", "Handicap Maiden",
    "Handicap Nursery", "Handicap Nursery Seller", "Handicap Seller",
    "Maiden", "Maiden Claimer", "Maiden Seller", "Non-Handicap",
    "Novices", "Seller",
]

NH_TYPES = [
    "Beginners Chase", "Chase", "Claimer Chase", "Claimer Hurdle",
    "Claimer NH Flat", "Handicap Chase", "Handicap Hunters Chase",
    "Handicap Hurdle", "Handicap Novices Chase", "Handicap Novices Hurdle",
    "Handicap Novices Seller Hurdle", "Handicap Seller Chase",
    "Handicap Seller Hurdle", "Hunters Chase", "Hurdle", "Maiden Chase",
    "Maiden Claimer Hurdle", "Maiden Handicap Hurdle", "Maiden Hunters Chase",
    "Maiden Hurdle", "Maiden NH Flat", "NH Flat", "Non-Handicap",
    "Novices Chase", "Novices Claimer Hurdle", "Novices Hunters Chase",
    "Novices Hurdle", "Novices Seller Hurdle", "Seller Chase", "Seller Hurdle",
]

# Reproduces parse_headgear() from the pre-pills S2_Explorer (commit 6412938^) so the
# old labels expand to exactly the combination strings they used to match.
LEGACY_HEADGEAR_PATTERNS = {
    "Blinkers":     r"blnk|h\+b",
    "Hood":         r"hood|h\+b",
    "Visor":        r"vsor",
    "Cheek Pieces": r"ckpc",
    "Eye Shield":   r"\beye\b",
    "Tongue Tie":   r"\btt\b",
}

# The old "NONE" option tested has_headgear == 0, which was the max of the five garment
# flags only -- tongue tie was not among them. A horse wearing nothing but a tongue tie
# therefore satisfied the old "NONE".
LEGACY_HEADGEAR_GARMENTS = ["Blinkers", "Hood", "Visor", "Cheek Pieces", "Eye Shield"]

# The old distance-move buckets were coarser than the current half-furlong labels, and
# used "Drop" where the current vocabulary uses "Down".
LEGACY_DIST_MOVE_MAP = {
    "Same":          ["Same"],
    "Up 0.5f":       ["Up 0.5f"],
    "Up 1f":         ["Up 1f"],
    "Up 1.5-2f":     ["Up 1.5f", "Up 2f"],
    "Up 2.5-3.5f":   ["Up 2.5f", "Up 3f", "Up 3.5f"],
    "Up 4-5.5f":     ["Up 4f", "Up 4.5f", "Up 5f", "Up 5.5f"],
    "Up 6f+":        ["Up 6f+"],
    "Drop 0.5f":     ["Down 0.5f"],
    "Drop 1f":       ["Down 1f"],
    "Drop 1.5-2f":   ["Down 1.5f", "Down 2f"],
    "Drop 2.5-3.5f": ["Down 2.5f", "Down 3f", "Down 3.5f"],
    "Drop 4-5.5f":   ["Down 4f", "Down 4.5f", "Down 5f", "Down 5.5f"],
    "Drop 6f+":      ["Down 6f+"],
    "First Run":     ["First Run"],
}

CANONICAL_KEYS = {
    "commission", "year_range", "months", "rcodes", "tracks", "going", "direction",
    "classes", "rt_flat", "rt_nh", "distance_range", "or_range", "or_rated_only", "age",
    "sex", "bred", "claim", "weight_range", "cr_groups", "days_groups", "headgear",
    "runners_range", "bsp_range", "trainer_changes", "prev_tr_groups", "trainer_returned",
    "runs_tr_groups", "runs_prev_groups", "exclude_incomplete", "dow", "week_range",
    "race_sex", "dist_move_groups", "best_3_groups", "best_5_groups", "best_10_groups",
    "rcm_groups", "gelded_runs", "nr_lto", "race_sex_lto", "rcode_lto", "headgear_lto",
    "headgear_change", "claim_lto", "owner_type_label", "direction_lto",
    "runners_lto_range", "placing_lto_groups", "dist_beaten_groups",
}

log = logging.getLogger("migrate_presets")


def expand_legacy_headgear(labels):
    """Expand old headgear labels to the combination strings they used to match."""
    matched = set()
    for label in labels:
        if label == "NONE":
            garment_patterns = [LEGACY_HEADGEAR_PATTERNS[g] for g in LEGACY_HEADGEAR_GARMENTS]
            combined = "|".join(garment_patterns)
            matched.update(v for v in HEADGEAR_VOCABULARY
                           if not re.search(combined, v.lower()))
        elif label in LEGACY_HEADGEAR_PATTERNS:
            pattern = LEGACY_HEADGEAR_PATTERNS[label]
            matched.update(v for v in HEADGEAR_VOCABULARY
                           if re.search(pattern, v.lower()))
        elif label in HEADGEAR_VOCABULARY:
            matched.add(label)
        else:
            log.warning("Unrecognised headgear label, dropped: %s", label)
    return sorted(matched)


def apply_tongue_tie(headgear, setting):
    """Old tongue_tie radio ANDed with the headgear filter rather than replacing it."""
    pattern = LEGACY_HEADGEAR_PATTERNS["Tongue Tie"]
    universe = headgear or list(HEADGEAR_VOCABULARY)
    if setting == "TT":
        return sorted(v for v in universe if re.search(pattern, v.lower()))
    return sorted(v for v in universe if not re.search(pattern, v.lower()))


def is_contiguous_distance(pills, furlong_universe):
    """A pill set only collapses to a range if it covers every step in its own span."""
    values = sorted(float(p.rstrip("f")) for p in pills)
    span = [f for f in furlong_universe if values[0] <= f <= values[-1]]
    return set(span) == set(values), values[0], values[-1]


def migrate(preset, name, furlong_universe, handicap_race_types):
    """Return (migrated_preset, list_of_change_descriptions, list_of_warnings)."""
    out = dict(preset)
    changes = []
    warnings = []

    # "NONE" is valid in both the old and new headgear vocabularies but means different
    # things, so it cannot be identified from its own value. Presence of any non-canonical
    # key proves the preset was written by the old app, which is the only reliable signal.
    written_by_old_app = bool(set(preset) - CANONICAL_KEYS)

    if "age_range" in out:
        low, high = out.pop("age_range")
        if [low, high] != [2, 15]:
            out["age"] = list(range(max(2, low), min(15, high) + 1))
            changes.append("age_range [{}, {}] -> age {}".format(low, high, out["age"]))
        else:
            changes.append("age_range [2, 15] dropped (full range)")

    if "month_range" in out:
        low, high = out.pop("month_range")
        if [low, high] != [1, 12]:
            out["months"] = MONTH_LABELS[low - 1:high]
            changes.append("month_range [{}, {}] -> months {}".format(low, high, out["months"]))
        else:
            changes.append("month_range [1, 12] dropped (full range)")

    if "distance_pills" in out:
        pills = out.pop("distance_pills")
        if pills:
            contiguous, low, high = is_contiguous_distance(pills, furlong_universe)
            if contiguous:
                out["distance_range"] = [low, high]
                changes.append("distance_pills ({} values) -> distance_range [{}, {}]".format(
                    len(pills), low, high))
            else:
                warnings.append(
                    "distance_pills is NOT contiguous ({} values spanning {}-{}f); "
                    "cannot collapse to a range without widening the filter. Left unset.".format(
                        len(pills), low, high))

    if "dm_groups" in out:
        legacy = out.pop("dm_groups")
        if legacy:
            expanded = []
            for label in legacy:
                if label in LEGACY_DIST_MOVE_MAP:
                    expanded.extend(LEGACY_DIST_MOVE_MAP[label])
                else:
                    warnings.append("Unrecognised dist-move bucket, dropped: {}".format(label))
            out["dist_move_groups"] = expanded
            changes.append("dm_groups ({} buckets) -> dist_move_groups ({} labels)".format(
                len(legacy), len(expanded)))

    legacy_headgear = out.get("headgear") or []
    if legacy_headgear and not set(legacy_headgear) <= set(HEADGEAR_VOCABULARY):
        expanded = expand_legacy_headgear(legacy_headgear)
        changes.append("headgear {} -> {}".format(legacy_headgear, expanded))
        out["headgear"] = expanded
    elif legacy_headgear and written_by_old_app:
        expanded = expand_legacy_headgear(legacy_headgear)
        if expanded != legacy_headgear:
            changes.append("headgear {} -> {} (old NONE admitted tongue-tie-only)".format(
                legacy_headgear, expanded))
            out["headgear"] = expanded

    if "tongue_tie" in out:
        setting = out.pop("tongue_tie")
        if setting in ("TT", "None"):
            before = out.get("headgear") or []
            out["headgear"] = apply_tongue_tie(before, setting)
            changes.append("tongue_tie '{}' folded into headgear ({} values)".format(
                setting, len(out["headgear"])))

    if "handicap" in out:
        setting = out.pop("handicap")
        if setting in ("Handicap", "Non-Handicap"):
            # The old filter tested the handicap column directly; the current app has no
            # such filter and expresses it through race type. The equivalent set is derived
            # from the data rather than assumed, because the race_type literal
            # "Non-Handicap" is itself flagged handicap = 1 and would select the opposite.
            wanted = handicap_race_types[0 if setting == "Non-Handicap" else 1]
            selected_rcodes = out.get("rcodes") or []
            if out.get("rt_flat") or out.get("rt_nh"):
                warnings.append(
                    "handicap '{}' not migrated: preset already carries a race-type "
                    "filter, so folding it in could contradict it.".format(setting))
            else:
                if selected_rcodes == ["National Hunt"]:
                    out["rt_nh"] = sorted(set(wanted) & set(NH_TYPES))
                    changes.append("handicap '{}' -> rt_nh ({} race types)".format(
                        setting, len(out["rt_nh"])))
                elif selected_rcodes and "National Hunt" not in selected_rcodes:
                    out["rt_flat"] = sorted(set(wanted) & set(FLAT_AW_TYPES))
                    changes.append("handicap '{}' -> rt_flat ({} race types)".format(
                        setting, len(out["rt_flat"])))
                else:
                    out["rt_nh"] = sorted(set(wanted) & set(NH_TYPES))
                    out["rt_flat"] = sorted(set(wanted) & set(FLAT_AW_TYPES))
                    changes.append("handicap '{}' -> rt_nh ({}) + rt_flat ({})".format(
                        setting, len(out["rt_nh"]), len(out["rt_flat"])))

    for legacy_key in ("include_2026", "total_dist_bt_lto_range", "race_other", "gelded"):
        if legacy_key in out:
            value = out.pop(legacy_key)
            if value not in ([], None, True):
                changes.append("{} = {} dropped (no current equivalent)".format(legacy_key, value))

    leftover = set(out) - CANONICAL_KEYS
    if leftover:
        warnings.append("Unhandled legacy keys remain: {}".format(sorted(leftover)))

    return out, changes, warnings


def load_reference_data():
    """Furlong universe and handicap race types come from the database, not guesswork."""
    from dotenv import dotenv_values
    from sqlalchemy import create_engine, text

    config = dotenv_values(NEWTON_ROOT / ".env")
    engine = create_engine(
        "mysql+pymysql://{HRB_DB_USER}:{HRB_DB_PASSWORD}@{HRB_DB_HOST}:{HRB_DB_PORT}/{HRB_DB_NAME}".format(**config)
    )
    with engine.connect() as connection:
        furlongs = [float(r[0]) for r in connection.execute(
            text("SELECT DISTINCT ROUND(dist_furlongs * 2) / 2 AS f FROM subset_2 "
                 "WHERE dist_furlongs IS NOT NULL ORDER BY f")).fetchall()]
        handicap_types = {
            0: [r[0] for r in connection.execute(text(
                "SELECT DISTINCT race_type FROM subset_2 WHERE handicap = 0")).fetchall()],
            1: [r[0] for r in connection.execute(text(
                "SELECT DISTINCT race_type FROM subset_2 WHERE handicap = 1")).fetchall()],
        }
    engine.dispose()
    return furlongs, handicap_types


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true",
                        help="write the migrated file (default is dry run)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")

    furlong_universe, handicap_race_types = load_reference_data()

    with open(PRESETS_FILE, encoding="utf-8") as handle:
        presets = json.load(handle)

    migrated = {}
    total_changes = 0
    total_warnings = 0

    for name, preset in presets.items():
        new_preset, changes, warnings = migrate(
            preset, name, furlong_universe, handicap_race_types)
        migrated[name] = new_preset
        if changes or warnings:
            log.info("")
            log.info("%s", name)
            for change in changes:
                log.info("    CHANGE   %s", change)
            for warning in warnings:
                log.info("    WARNING  %s", warning)
            total_changes += len(changes)
            total_warnings += len(warnings)

    log.info("")
    log.info("%d presets, %d changes, %d warnings", len(presets), total_changes, total_warnings)

    if not args.apply:
        log.info("Dry run. Nothing written. Pass --apply to write.")
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = PRESETS_FILE.with_name("subset2_presets.backup-{}.json".format(stamp))
    shutil.copy2(PRESETS_FILE, backup)
    log.info("Backup written to %s", backup.name)

    with open(PRESETS_FILE, "w", encoding="utf-8") as handle:
        json.dump(migrated, handle, indent=2)
    log.info("Migrated %s", PRESETS_FILE.name)


if __name__ == "__main__":
    main()
