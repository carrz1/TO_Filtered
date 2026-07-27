"""Today's trainer-owner connections, as structured data.

Connection Finder's matches CSV is a human-readable report: it carries section
banners, a repeated header and a summary block, so reading it back with a CSV
parser silently ingests those as data rows. Its matcher already returns the
matched records directly, so this module calls the pipeline in process and uses
the return value. The report file is left alone for reading by eye.

Racecards are fetched once and reused, which also makes the race-level fields
the pipeline discards -- surface, going, region, race name, sex restriction --
available for rebuilding subset_2's columns.
"""

import logging
import sys

import pandas as pd

from config import SUPPORTED_REGIONS, TO_PROJECT_ROOT, normalise_track

sys.path.insert(0, str(TO_PROJECT_ROOT))

import API_pipeline
from TO_API import find_name_similarities

log = logging.getLogger(__name__)

# Keyed on the same values flatten_runners writes into Track and Time, so the
# join back onto the matcher's output is exact rather than approximate: both
# sides derive from one racecards payload within a single run.
RACE_KEY = ("Track", "Time")


def _race_lookup(racecards):
    lookup = {}
    for race in racecards:
        key = (normalise_track(race.get("course", "")),
               race.get("off_dt", "")[11:16])
        lookup[key] = {
            "Surface":        race.get("surface", ""),
            "Going":          race.get("going", ""),
            "Region":         race.get("region", ""),
            "RaceName":       race.get("race_name", ""),
            "SexRestriction": race.get("sex_restriction", ""),
            "AgeBand":        race.get("age_band", ""),
            "RatingBand":     race.get("rating_band", ""),
            "RaceId":         race.get("race_id", ""),
        }
    return lookup


def _horse_lookup(racecards):
    lookup = {}
    for race in racecards:
        key = (normalise_track(race.get("course", "")),
               race.get("off_dt", "")[11:16])
        for runner in race.get("runners", []):
            lookup[key + (runner.get("horse", ""),)] = {
                "HorseId": runner.get("horse_id", ""),
                "Jockey":  runner.get("jockey", ""),
                "Dob":     runner.get("dob", ""),
            }
    return lookup


def fetch_todays_connections():
    """Run the Connection Finder pipeline and return its matches as a DataFrame.

    Returns (matches, racecards). Confidence is HIGH or REVIEW exactly as
    Connection Finder assigns it; no match is discarded here.
    """
    username, password = API_pipeline.load_credentials()

    racecards = API_pipeline.fetch_racecards(username, password)
    racecards = [r for r in racecards if r.get("region") in SUPPORTED_REGIONS]
    log.info("Kept %d racecards for regions %s", len(racecards), ", ".join(SUPPORTED_REGIONS))

    completed, starters = API_pipeline.fetch_starters(username, password)
    rows = API_pipeline.flatten_runners(racecards, completed, starters)

    # The matcher resolves exceptions.csv relative to its input file, so the
    # runners CSV has to be written where Connection Finder normally writes it.
    runners_csv = API_pipeline.save_runners_csv(rows)
    matches_csv = API_pipeline.OUTPUT_DIR / (API_pipeline.TODAY + "_matches.csv")

    high_rows, review_rows = find_name_similarities(
        csv_path=str(runners_csv),
        trainer_col="Trainer",
        owner_col="Owner",
        output_path=str(matches_csv),
    )
    log.info("Matcher returned %d HIGH and %d REVIEW", len(high_rows), len(review_rows))

    matches = pd.DataFrame(high_rows + review_rows)
    if matches.empty:
        return matches, racecards

    matches["Track"] = matches["Track"].apply(normalise_track)

    races = _race_lookup(racecards)
    horses = _horse_lookup(racecards)

    race_fields = pd.DataFrame(
        [races.get((t, tm), {}) for t, tm in zip(matches["Track"], matches["Time"])],
        index=matches.index,
    )
    horse_fields = pd.DataFrame(
        [horses.get((t, tm, h), {}) for t, tm, h
         in zip(matches["Track"], matches["Time"], matches["Horse"])],
        index=matches.index,
    )

    matches = pd.concat([matches, race_fields, horse_fields], axis=1)

    unresolved = matches["RaceId"].isna() | (matches["RaceId"] == "")
    if unresolved.any():
        log.warning("%d match(es) could not be joined back to a racecard", int(unresolved.sum()))

    return matches, racecards
