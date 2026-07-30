"""Run the daily selection end to end.

Fetches today's connections, rebuilds each runner's history features, reshapes
them into the database's column vocabulary, and applies every in-season system
through the shared filter engine.
"""

import csv
import json
import logging
import sys

import pandas as pd
from dotenv import dotenv_values
from sqlalchemy import create_engine, text

from config import LOG_FILE, NEWTON_ROOT, OUTPUT_DIR, PRESETS_FILE

sys.path.insert(0, str(NEWTON_ROOT))

import history
import s2_filters
import selector
import todays_card
from connections import fetch_todays_connections

log = logging.getLogger(__name__)

DISPLAY_COLUMNS = ["Time", "Track", "Horse", "Trainer", "Owner",
                   "Confidence", "System", "RequiredBSP"]

FILTER_LABELS = {
    "months": "Months", "rcodes": "Code", "tracks": "Tracks", "going": "Going",
    "direction": "Track direction", "classes": "Class", "rt_flat": "Race type (Flat/AW)",
    "rt_nh": "Race type (NH)", "distance_range": "Distance (furlongs)",
    "or_range": "Official rating", "or_rated_only": "Rated horses only",
    "age": "Age", "sex": "Sex", "bred": "Bred", "claim": "Jockey claim",
    "weight_range": "Weight (lbs)", "cr_groups": "Career runs",
    "days_groups": "Days since last run", "headgear": "Headgear",
    "runners_range": "Number of runners", "trainer_changes": "Trainer changes",
    "prev_tr_groups": "Previous trainers", "trainer_returned": "Trainer returned",
    "runs_tr_groups": "Runs for current trainer", "runs_prev_groups": "Runs for previous trainers",
    "exclude_incomplete": "Complete history only", "dow": "Day of week",
    "week_range": "Week of year", "race_sex": "Race sex restriction",
    "dist_move_groups": "Distance move", "best_3_groups": "Best of last 3",
    "best_5_groups": "Best of last 5", "best_10_groups": "Best of last 10",
    "rcm_groups": "Class move", "gelded_runs": "Runs since gelded",
    "nr_lto": "Non-runner last time", "race_sex_lto": "Race sex last time",
    "rcode_lto": "Code last time", "headgear_lto": "Headgear last time",
    "headgear_change": "Headgear change", "claim_lto": "Claim last time",
    "owner_type_label": "Owner type", "direction_lto": "Direction last time",
    "runners_lto_range": "Runners last time", "placing_lto_groups": "Finish last time",
    "dist_beaten_groups": "Beaten by last time",
}

# Systems whose criteria cannot be fully tested from a racecard. Reported on the
# page so a selection is never read as more thoroughly checked than it was.
UNTESTABLE_FIELDS = {
    "nr_lto": "non-runner last time out is not yet derived",
    "claim": "jockey claim is not published on the current API plan",
    "claim_lto": "jockey claim is not published on the current API plan",
    "rcm_groups": "class move is not yet derived for Irish races",
}


def make_engine():
    config = dotenv_values(NEWTON_ROOT / ".env")
    return create_engine(
        "mysql+pymysql://{HRB_DB_USER}:{HRB_DB_PASSWORD}@{HRB_DB_HOST}:{HRB_DB_PORT}/{HRB_DB_NAME}".format(**config)
    )


def describe_value(key, value):
    if isinstance(value, list):
        if len(value) == 2 and all(isinstance(v, (int, float)) for v in value):
            return "{} to {}".format(value[0], value[1])
        return ", ".join(str(v) for v in value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def describe_system(preset):
    """A readable list of what a system actually restricts on."""
    applied = selector.active_filters(preset)
    rows = [{"label": FILTER_LABELS.get(key, key), "value": describe_value(key, value)}
            for key, value in applied.items()]
    rows.sort(key=lambda row: row["label"])

    caveats = [note for field, note in UNTESTABLE_FIELDS.items() if field in applied]
    return rows, sorted(set(caveats))


def database_freshness(engine):
    with engine.connect() as connection:
        latest = connection.execute(text("SELECT MAX(racedate) FROM hrb_newton")).scalar()
    return pd.Timestamp(latest) if latest else None


def compute_system_stats(preset, snapshot):
    """A system's historical performance against the full subset_2 backtest.

    Unlike selector.run(), bsp_range and year_range are NOT neutralised here --
    this reports what the system actually did in the backtest, the same
    numbers S2 Explorer's own summary row would show for it.
    """
    filters = s2_filters.preset_to_filters(preset, snapshot)
    filtered = s2_filters.apply_filters(snapshot, filters)
    filtered = s2_filters.calc_pl(filtered, preset.get("commission", 0.05))
    stats = s2_filters.compute_stats(filtered)

    year_pl = []
    if not filtered.empty:
        by_year = filtered.groupby("year")["profit"].sum().round(2)
        year_pl = [{"year": int(year), "pl": float(pl)} for year, pl in by_year.items()]

    return stats, year_pl


def run(today=None):
    """Return everything the page needs for one day's selections."""
    today = pd.Timestamp(today or pd.Timestamp.today().normalize())
    log.info("Selection run for %s", today.date())

    matches, _ = fetch_todays_connections()
    engine = make_engine()
    try:
        latest_race = database_freshness(engine)
        if matches.empty:
            return {"selections": [], "skipped": [], "systems": {}, "meta": {
                "date": str(today.date()), "connections": 0, "systems_run": 0,
                "history_current_to": str(latest_race.date()) if latest_race is not None else None,
                "stale_runners": 0}}

        features = history.build(engine, matches, today)
        card = todays_card.build(engine, matches, features, today)
        headgear_vocabulary = [
            r[0] for r in engine.connect().execute(
                text("SELECT DISTINCT headgear FROM hrb_newton WHERE headgear IS NOT NULL")).fetchall()
        ]
        # Loaded here, inside the engine's lifetime, in case no cached Parquet
        # snapshot exists yet and one has to be built from subset_2. Once
        # cached this is a fast Parquet read regardless.
        snapshot = s2_filters.load_snapshot(engine)
    finally:
        engine.dispose()

    card = s2_filters.add_derived_columns(card)
    presets = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
    selections, skipped = selector.run(card, presets, today, headgear_vocabulary)

    # Every connection is shown, not only system qualifiers -- a horse with no
    # qualifying system still gets one row, with System and RequiredBSP blank,
    # so this page covers what Connection Finder shows plus what qualifies.
    base = matches[["Time", "Track", "Horse", "Trainer", "Owner", "Confidence"]].join(
        card[["history_stale", "headgear_certain"]])

    if selections.empty:
        merged = base.copy()
        merged["System"] = None
        merged["RequiredBSP"] = None
    else:
        merged = base.merge(
            selections[["index", "System", "RequiredBSP"]],
            how="left", left_index=True, right_on="index")

    merged = merged.sort_values(["Time", "Track", "Horse"])

    rows = []
    for _, row in merged.iterrows():
        rows.append({
            "Time": row["Time"], "Track": row["Track"], "Horse": row["Horse"],
            "Trainer": row["Trainer"], "Owner": row["Owner"],
            "Confidence": row["Confidence"],
            "System": row["System"] if pd.notna(row["System"]) else "",
            "RequiredBSP": row["RequiredBSP"] if pd.notna(row["RequiredBSP"]) else "",
            "Stale": bool(row["history_stale"]),
            "HeadgearUncertain": not bool(row["headgear_certain"]),
        })

    systems = {}
    for name in sorted({row["System"] for row in rows if row["System"]}):
        filters, caveats = describe_system(presets[name])
        stats, year_pl = compute_system_stats(presets[name], snapshot)
        systems[name] = {"filters": filters, "caveats": caveats, "stats": stats, "year_pl": year_pl}

    save_csv(rows, today)

    return {
        "selections": rows,
        "skipped": skipped.to_dict("records") if not skipped.empty else [],
        "systems": systems,
        "meta": {
            "date": str(today.date()),
            "connections": len(matches),
            "systems_run": len(presets) - len(skipped),
            "history_current_to": str(latest_race.date()) if latest_race is not None else None,
            "stale_runners": int(card["history_stale"].sum()),
        },
    }


def save_csv(rows, today):
    OUTPUT_DIR.mkdir(exist_ok=True)
    path = OUTPUT_DIR / "{}_selections.csv".format(today.date())
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=DISPLAY_COLUMNS + ["Stale", "HeadgearUncertain"],
                                quoting=csv.QUOTE_ALL, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    log.info("Selections saved -> %s", path)
    return path


def configure_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)s  %(message)s",
        handlers=[logging.FileHandler(LOG_FILE, encoding="utf-8"), logging.StreamHandler()],
    )
