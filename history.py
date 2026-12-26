"""Reconstruct each of today's runners' history features from hrb_newton.

Every filter that looks backwards -- career runs, the trainer-change columns,
and the whole last-time-out family -- has to be rebuilt for a horse that has not
run yet. The rules are mirrored from NEWTON_Build.py so that a runner's features
today match what its row would hold once the race is in the database.

History comes from hrb_newton rather than subset_2: subset_2 is filtered to rows
with owner data and covers only a fifth of a typical card, which would make most
runners look like debutants and fabricate qualifiers for the debut systems.
"""

import logging
import re

import pandas as pd
from sqlalchemy import text

log = logging.getLogger(__name__)

HISTORY_COLUMNS = """
    horse_name, bred, name_reused, racedate, racetime, trainer, career_runs,
    dist_furlongs, race_class, rcode, race_type, race_sex, track_direction,
    num_runners, headgear, claim, placing_numerical, total_dist_bt,
    gelded, gelded_run_num, official_rating, horse_age
"""

# Ordered worst-to-best so a genuine finish always beats a non-completion,
# matching build_best_nruns' stated priority.
_DNC_PRIORITY = ["Did Not Complete - Other", "Unseated Rider", "Fell", "Pulled Up"]


def _without_qualifier(name):
    """Drop bracketed qualifiers such as the '(Jnr)' in 'Hannon (Jnr), Richard'.

    Left in place they become the last token of the reversed name, so a horse
    that never left its trainer reads as having changed -- a phantom trainer
    change layered on top of the real ones prev_tr exists to record.
    """
    return re.sub(r"\s*\([^)]*\)", "", str(name)).strip()


def _first_partner(name):
    """Keep only the first trainer of a partnership.

    Joint licences appear as 'Muir, W R & Grassick, C' or
    'Killahena, David / Mcpherson, Graeme'. NEWTON_Build takes the first token
    of the whole string, so it keys the partnership on the first trainer named.
    Reading the last name instead makes every run under a partnership look like
    a different trainer from the same partnership's other runs.
    """
    return re.split(r"\s*[&/]\s*", str(name).strip())[0]


_GENERATION = {"jnr", "jr", "snr", "sr", "ii", "iii"}


def canonical_surname(trainer):
    """One surname rule for both name formats.

    hrb_newton writes 'Surname, Firstname'; the API writes 'Firstname Surname'.
    Both sides must reduce to the same token or a horse that never moved yard
    reads as having changed trainer. The variations that actually occur in the
    data are joint licences ('Muir, W R & Grassick, C'), shared forenames
    ('Charlton, Roger/Harry'), generational suffixes ('McCain Jnr, D'),
    bracketed qualifiers ('Hannon (Jnr), Richard') and a missing space after
    the comma ('Herrington,M').
    """
    if not trainer:
        return ""

    first = re.split(r"\s*[&/]\s*", str(trainer).strip())[0]
    first = re.sub(r"\s*\([^)]*\)", "", first).strip()

    # A comma means the surname leads, which is the database's own ordering.
    surname = first.split(",")[0].strip() if "," in first else first

    tokens = [t for t in surname.split() if t.lower().strip(".") not in _GENERATION]
    if not tokens:
        return ""
    # Without a comma the name reads forename-first, so the surname trails.
    return (tokens[0] if "," in first else tokens[-1]).lower().strip(".,")


def api_trainer_surname(trainer):
    return canonical_surname(trainer)


def db_trainer_surname(trainer):
    return canonical_surname(trainer)


def db_horse_name(name):
    """A racecard horse name in the form hrb_newton stores it.

    The database keeps letters and spaces only: apostrophes are stripped
    ("He's A Latchico" is stored as "Hes A Latchico") and the country suffix is
    dropped ("Foo (IRE)"). Looking up the racecard name as written misses every
    such horse, which then reads as a first-time-out debutant and fabricates
    qualifiers for the debut systems.
    """
    name = re.sub(r"\s*\([^)]*\)", "", str(name or ""))
    name = re.sub(r"[^A-Za-z ]", "", name)
    return re.sub(r"\s+", " ", name).strip().upper()


def load_history(engine, horse_names):
    """Every hrb_newton row for the named horses, oldest first.

    hrb_newton identifies a horse by (horse_name, bred, name_reused), not by
    name alone -- names get reused across different animals. Keying on the name
    only splices two horses' careers together, which corrupts career_runs, the
    trainer timeline and every last-time-out field at once.

    A racecard gives no name_reused, so where one name maps to several
    identities the most recently active is taken: the horse declared today is
    the one still running.
    """
    if not horse_names:
        return pd.DataFrame()
    # No UPPER() around horse_name: the column's collation already ignores case,
    # and wrapping it stops MySQL using the index (full scan of 2.9M rows).
    query = text(
        "SELECT " + HISTORY_COLUMNS + " FROM hrb_newton "
        "WHERE horse_name IN :names"
    ).bindparams(names=tuple(sorted({db_horse_name(n) for n in horse_names})))
    history = pd.read_sql(query, engine)
    history["racedate"] = pd.to_datetime(history["racedate"])
    history["key"] = history["horse_name"].str.upper().str.strip()
    history["bred"] = history["bred"].fillna("")
    history["identity"] = list(zip(history["key"], history["bred"],
                                   history["name_reused"].fillna(0)))

    # Racing age increments on 1 January, so year-of-race minus age gives the
    # foaling year. It is constant for a real horse and differs between two
    # animals sharing a name, which name and breeding region alone cannot
    # separate -- and a racecard carries no name_reused to key on directly.
    history["foal_year"] = (history["racedate"].dt.year
                            - pd.to_numeric(history["horse_age"], errors="coerce"))

    return history.sort_values(["key", "career_runs", "racedate"])


def select_identity(candidates, bred=None, foal_year=None):
    """Narrow one name's rows to a single horse.

    A racecard carries no name_reused, so identity is resolved from what it does
    carry: breeding region first, then foaling year, then most recent activity
    on the grounds that the horse declared today is the one still running.
    Getting this wrong splices two animals' careers into one.
    """
    if candidates is None or candidates.empty:
        return candidates

    groups = list(dict(tuple(candidates.groupby("identity"))).values())

    # A horse's foaling year is fixed, so a same-named animal foaled years away
    # cannot be it. Without this a lone old namesake (a 1995 foal for a 2-year-old
    # debutant) is accepted just because it is the only candidate, and its dead
    # career is read as the debutant's history. Two years of slack absorbs the odd
    # mis-recorded age.
    if foal_year is not None and not (isinstance(foal_year, float) and pd.isna(foal_year)):
        plausible = []
        for g in groups:
            modal = g["foal_year"].mode(dropna=True)
            if modal.empty or (modal - foal_year).abs().min() <= 2:
                plausible.append(g)
        if not plausible:
            return candidates.iloc[0:0]
        groups = plausible

    if len(groups) == 1:
        return groups[0]

    for discriminator, wanted in (("bred", bred), ("foal_year", foal_year)):
        if wanted is None or (isinstance(wanted, float) and pd.isna(wanted)):
            continue
        matching = [g for g in groups
                    if (g[discriminator].mode(dropna=True) == wanted).any()]
        if len(matching) == 1:
            return matching[0]
        if matching:
            groups = matching

    return max(groups, key=lambda g: g["racedate"].max())


def _best_finish(placings):
    numeric = [int(p) for p in placings if str(p).isdigit()]
    if numeric:
        return str(min(numeric))
    for label in reversed(_DNC_PRIORITY):
        if label in set(placings):
            return label
    return None


def _newton_timeline(past_surnames, past_career_runs, today_surname, today_career_runs):
    """Replay NEWTON_Build._process_timeline with today's run appended.

    Returns (prev_tr, runs_prev_tr, runs_tr, trainer_returned) as they would be
    stored for today's race.
    """
    timeline = list(zip(past_career_runs, past_surnames))
    timeline.append((today_career_runs, today_surname))
    timeline.sort(key=lambda entry: entry[0])

    current = None
    prev_tr = 0
    runs_prev_tr = 0
    seen = set()
    returned = False

    for career_runs, surname in timeline:
        if current is None:
            current = surname
            returned = False
        elif surname != current:
            seen.add(current)
            prev_tr = len(seen)
            runs_prev_tr = career_runs
            returned = surname in seen
            current = surname

    return prev_tr, runs_prev_tr, today_career_runs - runs_prev_tr, int(returned)


def derive(runner, horse_history, today):
    """Build one runner's history-derived fields.

    runner needs Horse, Trainer, Dist and DSLR. Returns a dict of raw subset_2
    column names plus resolution flags describing what could not be established.
    """
    surname = api_trainer_surname(runner["Trainer"])

    if horse_history is None or horse_history.empty:
        return {
            "career_runs": 0,
            "prev_tr": 0, "runs_prev_tr": 0, "runs_tr": 0,
            "trainer_returned": 0, "history_complete": 1,
            "dist_move": None, "race_class_move": None,
            "best_3runs": None, "best_5runs": None, "best_10runs": None,
            "rcode_lto": None, "race_sex_lto": None, "headgear_lto": None,
            "claim_lto": None, "track_direction_lto": None,
            "num_runners_lto": None, "placing_numerical_lto": None,
            "total_dist_bt_lto": None, "headgear_change": None,
            "gelded": 0, "gelded_run_num": None,
            "is_debutant": True, "history_found": False, "history_stale": False,
        }

    last = horse_history.iloc[-1]
    career_runs = int(last["career_runs"]) + 1

    prev_tr, runs_prev_tr, runs_tr, returned = _newton_timeline(
        horse_history["trainer"].apply(db_trainer_surname).tolist(),
        horse_history["career_runs"].astype(int).tolist(),
        surname,
        career_runs,
    )

    today_furlongs = pd.to_numeric(runner.get("Dist"), errors="coerce")
    last_furlongs = pd.to_numeric(last["dist_furlongs"], errors="coerce")
    dist_move = None
    if pd.notna(today_furlongs) and pd.notna(last_furlongs):
        dist_move = float(today_furlongs) - float(last_furlongs)

    placings = horse_history["placing_numerical"].tolist()

    # The API reports days since the last run; if the database's newest row for
    # this horse is older than that implies, a run is missing and every
    # last-time-out field below is drawn from the wrong race.
    stale = False
    days_since = pd.to_numeric(runner.get("DSLR"), errors="coerce")
    if pd.notna(days_since):
        expected_last = today - pd.Timedelta(days=int(days_since))
        stale = last["racedate"].date() < expected_last.date()

    return {
        "career_runs": career_runs,
        "prev_tr": prev_tr,
        "runs_prev_tr": runs_prev_tr,
        "runs_tr": runs_tr,
        "trainer_returned": returned,
        "history_complete": 1,
        "last_run": last["racedate"],
        "dist_move": dist_move,
        "race_class_move": None,
        "best_3runs": _best_finish(placings[-3:]),
        "best_5runs": _best_finish(placings[-5:]),
        "best_10runs": _best_finish(placings[-10:]),
        "rcode_lto": last["rcode"],
        "race_sex_lto": last["race_sex"],
        "headgear_lto": last["headgear"],
        "claim_lto": last["claim"],
        "track_direction_lto": last["track_direction"],
        "num_runners_lto": last["num_runners"],
        "placing_numerical_lto": last["placing_numerical"],
        "total_dist_bt_lto": last["total_dist_bt"],
        "headgear_change": None,
        "gelded": int(last["gelded"]) if pd.notna(last["gelded"]) else 0,
        "gelded_run_num": last["gelded_run_num"],
        "is_debutant": False,
        "history_found": True,
        "history_stale": bool(stale),
    }


def build(engine, matches, today):
    """Derive history features for every row of the matches frame."""
    history = load_history(engine, matches["Horse"].dropna().tolist())
    by_name = dict(tuple(history.groupby("key"))) if not history.empty else {}

    derived = []
    for _, runner in matches.iterrows():
        age = pd.to_numeric(runner.get("Age"), errors="coerce")
        foal_year = today.year - age if pd.notna(age) else None
        candidates = by_name.get(db_horse_name(runner["Horse"]))
        derived.append(derive(runner, select_identity(
            candidates, str(runner.get("Bred") or "") or None, foal_year), today))
    features = pd.DataFrame(derived, index=matches.index)

    log.info("History resolved for %d of %d runners (%d debutants, %d stale)",
             int(features["history_found"].sum()), len(features),
             int(features["is_debutant"].sum()), int(features["history_stale"].sum()))
    return features
