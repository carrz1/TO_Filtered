"""Validation gate for history.py.

Rebuilds the history features for a past race date using only the rows that
preceded it, then compares them field by field against what hrb_newton actually
stored for those same runners. Any disagreement is a bug in the derivation, not
a difference of opinion -- the database rows are ground truth.

Inspecting today's output cannot catch a systematic error, because there is
nothing to check it against. This can.

Usage:
    python validate_history.py 2026-07-10
"""

import argparse
import logging
import sys

import pandas as pd
from dotenv import dotenv_values
from sqlalchemy import create_engine, text

from config import NEWTON_ROOT
from history import derive, select_identity

log = logging.getLogger("validate_history")

# Derived field -> the hrb_newton column holding the stored truth.
COMPARISONS = {
    "career_runs":           "career_runs",
    "prev_tr":               "prev_tr",
    "runs_prev_tr":          "runs_prev_tr",
    "runs_tr":               "runs_tr",
    "trainer_returned":      "trainer_returned",
    "dist_move":             "dist_move",
    "best_3runs":            "best_3runs",
    "best_5runs":            "best_5runs",
    "best_10runs":           "best_10runs",
    "rcode_lto":             "rcode_lto",
    "race_sex_lto":          "race_sex_lto",
    "headgear_lto":          "headgear_lto",
    "claim_lto":             "claim_lto",
    "track_direction_lto":   "track_direction_lto",
    "num_runners_lto":       "num_runners_lto",
    "placing_numerical_lto": "placing_numerical_lto",
    "total_dist_bt_lto":     "total_dist_bt_lto",
}


def make_engine():
    config = dotenv_values(NEWTON_ROOT / ".env")
    return create_engine(
        "mysql+pymysql://{HRB_DB_USER}:{HRB_DB_PASSWORD}@{HRB_DB_HOST}:{HRB_DB_PORT}/{HRB_DB_NAME}".format(**config)
    )


def comparable(value):
    """Normalise for comparison so 2 == '2' and NULL == NaN == None."""
    if value is None or (isinstance(value, float) and value != value) or value is pd.NA:
        return None
    if isinstance(value, (int, float)):
        return round(float(value), 3)
    text_value = str(value).strip()
    if text_value == "":
        return None
    try:
        return round(float(text_value), 3)
    except ValueError:
        return text_value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("date", help="race date to validate, YYYY-MM-DD")
    parser.add_argument("--limit", type=int, default=400, help="max runners to check")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    engine = make_engine()

    target = pd.Timestamp(args.date)
    subjects = pd.read_sql(
        text("SELECT * FROM hrb_newton WHERE racedate = :d LIMIT :n")
        .bindparams(d=target.date(), n=args.limit),
        engine,
    )
    if subjects.empty:
        log.error("No rows in hrb_newton for %s", args.date)
        sys.exit(1)
    log.info("Validating %d runners from %s", len(subjects), args.date)

    names = tuple(sorted({n.upper() for n in subjects["horse_name"].dropna()}))
    past = pd.read_sql(
        text("SELECT * FROM hrb_newton WHERE UPPER(horse_name) IN :names AND racedate < :d")
        .bindparams(names=names, d=target.date()),
        engine,
    )
    engine.dispose()

    past["racedate"] = pd.to_datetime(past["racedate"])
    past["key"] = past["horse_name"].str.upper().str.strip()
    past["bred"] = past["bred"].fillna("")
    past["identity"] = list(zip(past["key"], past["bred"],
                                past["name_reused"].fillna(0)))
    past["foal_year"] = (past["racedate"].dt.year
                         - pd.to_numeric(past["horse_age"], errors="coerce"))
    past = past.sort_values(["key", "career_runs", "racedate"])
    by_horse = dict(tuple(past.groupby("key")))

    agreements = {field: 0 for field in COMPARISONS}
    disagreements = {field: [] for field in COMPARISONS}
    checked = 0

    for _, stored in subjects.iterrows():
        key = str(stored["horse_name"]).upper().strip()
        foal_year = target.year - pd.to_numeric(stored["horse_age"], errors="coerce")
        runner = {
            "Horse":   stored["horse_name"],
            "Trainer": _api_style(stored["trainer"]),
            "Dist":    stored["dist_furlongs"],
            "DSLR":    stored["days_since_lr"],
        }
        result = derive(runner, select_identity(
            by_horse.get(key), stored["bred"] or None, foal_year), target)
        checked += 1
        for field, column in COMPARISONS.items():
            got = comparable(result.get(field))
            want = comparable(stored.get(column))
            if got == want:
                agreements[field] += 1
            else:
                disagreements[field].append((stored["horse_name"], want, got))

    print()
    print("{:<24} {:>8} {:>8} {:>9}".format("FIELD", "AGREE", "DIFFER", "ACCURACY"))
    print("-" * 53)
    for field in COMPARISONS:
        agree = agreements[field]
        differ = len(disagreements[field])
        print("{:<24} {:>8} {:>8} {:>8.1f}%".format(
            field, agree, differ, 100.0 * agree / checked))

    print()
    for field in COMPARISONS:
        if disagreements[field]:
            print("{} -- first 5 of {}:".format(field, len(disagreements[field])))
            for horse, want, got in disagreements[field][:5]:
                print("    {:<28} stored={!r:<22} derived={!r}".format(horse, want, got))


def _api_style(db_trainer):
    """hrb_newton stores 'Surname, Firstname'; the API sends 'Firstname Surname'.

    Validation must feed derive() the same shape it sees in production, or it
    would test the wrong surname-extraction path.
    """
    parts = [p.strip() for p in str(db_trainer).split(",")]
    if len(parts) == 2:
        return "{} {}".format(parts[1], parts[0])
    return str(db_trainer)


if __name__ == "__main__":
    main()
