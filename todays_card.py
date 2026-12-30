"""Reshape today's connections into the column shape subset_2 uses.

Once a runner carries the same raw columns a database row does, the shared
filter engine can be run against it unchanged. No filter logic lives here --
this module only translates today's racecard into the vocabulary the engine
already speaks.
"""

import logging
import re
import sys

import pandas as pd
from sqlalchemy import text

from config import NEWTON_ROOT
from headgear import build_combination_table, translate

sys.path.insert(0, str(NEWTON_ROOT))

from owner_classifier.classify import classify_owner_type

log = logging.getLogger(__name__)

NH_RACE_TYPES = {"Hurdle", "Chase", "NH Flat"}
ALL_WEATHER_SURFACES = {"AW"}

# Placeholder standing in for an unknowable pre-race Betfair SP. See build().
NEUTRAL_BSP = 0.0

# Non-handicap qualifiers, in the order the database composes them, e.g.
# "Handicap Novices Hurdle" or "Maiden NH Flat".
_QUALIFIERS = [
    ("Novices", r"\bnovice"),
    ("Maiden", r"\bmaiden\b"),
    ("Beginners", r"\bbeginners?\b"),
    ("Hunters", r"\bhunters?\b"),
    ("Claimer", r"\bclaim"),
    ("Seller", r"\bsell|\bauction\b"),
    ("Nursery", r"\bnursery\b"),
]


def derive_rcode(race_type, surface):
    """National Hunt takes precedence: jumps racing also runs on all-weather."""
    if str(race_type).strip() in NH_RACE_TYPES:
        return "National Hunt"
    if str(surface).strip() in ALL_WEATHER_SURFACES:
        return "All Weather"
    return "Flat"


def derive_race_type(race_name, api_type):
    """Compose the database's race_type label from the race title.

    The Basic racecard gives only the discipline, so the category has to come
    from the race name. Only one saved system filters on race_type, and its
    requirement is the handicap / non-handicap split rather than the exact
    label, which the name states plainly.
    """
    name = str(race_name or "").lower()
    # Measured against 776,833 races since 2020: 100% correct for National Hunt
    # and zero false positives overall. Flat races are the weak case -- many are
    # handicaps whose sponsor-dominated titles never say so -- so this must not
    # be trusted outside National Hunt. See race_type_reliable in build().
    is_handicap = bool(re.search(r"\bhandicap\b|\bh'?cap\b", name))

    discipline = str(api_type or "").strip()
    if discipline == "Hurdle":
        suffix = "Hurdle"
    elif discipline == "Chase":
        suffix = "Chase"
    elif discipline == "NH Flat":
        suffix = "NH Flat"
    else:
        suffix = ""

    qualifiers = [label for label, pattern in _QUALIFIERS if re.search(pattern, name)]

    parts = (["Handicap"] if is_handicap else []) + qualifiers
    if suffix:
        parts.append(suffix)
    elif not parts:
        return "Handicap" if is_handicap else "Non-Handicap"

    return " ".join(parts)


def track_directions(engine):
    """Each track's usual direction, which no racecard field supplies."""
    counts = pd.read_sql(
        text("SELECT track, track_direction, COUNT(*) n FROM hrb_newton "
             "WHERE track_direction IS NOT NULL GROUP BY track, track_direction"),
        engine,
    )
    most_common = counts.sort_values("n").groupby("track").tail(1)
    return dict(zip(most_common["track"], most_common["track_direction"]))


def _numeric(value, default=0):
    number = pd.to_numeric(value, errors="coerce")
    return default if pd.isna(number) else number


def build(engine, matches, features, today):
    """Combine today's racecard fields with derived history into subset_2 shape."""
    headgear_table = build_combination_table(
        [r[0] for r in engine.connect().execute(
            text("SELECT DISTINCT headgear FROM hrb_newton WHERE headgear IS NOT NULL")).fetchall()]
    )
    directions = track_directions(engine)

    card = pd.DataFrame(index=matches.index)

    card["racedate"] = today
    card["day_of_week"] = today.isoweekday()
    card["week_num"] = today.isocalendar().week
    card["track"] = matches["Track"]
    card["going"] = matches.get("Going", "")
    card["track_direction"] = matches["Track"].map(directions)

    card["dist_furlongs"] = pd.to_numeric(matches["Dist"], errors="coerce")
    card["race_class"] = matches["Class"]
    card["num_runners"] = matches["SoF"].apply(lambda v: _numeric(v, 0)).astype(int)
    card["rcode"] = [derive_rcode(t, s) for t, s
                     in zip(matches["Type"], matches.get("Surface", ""))]
    card["race_type"] = [derive_race_type(n, t) for n, t
                         in zip(matches.get("RaceName", ""), matches["Type"])]
    # Only National Hunt titles state their category reliably; on the Flat a
    # great many handicaps are named after a sponsor and nothing else.
    card["race_type_reliable"] = card["rcode"] == "National Hunt"
    card["race_sex"] = "Mixed"

    card["horse_age"] = matches["Age"].apply(lambda v: _numeric(v, 0)).astype(int)
    card["horse_sex"] = matches["Sex"]
    card["bred"] = matches["Bred"]
    card["pounds"] = matches["Lbs"].apply(lambda v: _numeric(v, 0)).astype(int)
    card["official_rating"] = matches["OR"].apply(lambda v: _numeric(v, 0)).astype(int)

    # A blank last-run figure is the racecard's first-time-out marker; the
    # database encodes the same thing as a negative days_since_lr.
    card["days_since_lr"] = matches["DSLR"].apply(lambda v: _numeric(v, -1)).astype(int)

    translated = [translate(code, headgear_table) for code in matches["H"].fillna("")]
    card["headgear"] = [value if value is not None else "NONE" for value, _ in translated]
    card["headgear_certain"] = [certain for _, certain in translated]

    # Today's claim is shown after the jockey's name, e.g. "Jack Power(5)"; a
    # name with no figure is a jockey claiming nothing. A card with no Jockey
    # column leaves the claim unknown: zero is the database's default.
    if "Jockey" in matches:
        claim = matches["Jockey"].fillna("").astype(str).str.extract(r"\((\d+)\)\s*$")[0]
        card["claim"] = pd.to_numeric(claim).fillna(0).astype(int).values
        card["claim_known"] = True
    else:
        card["claim"] = 0
        card["claim_known"] = False

    card["handicap"] = card["race_type"].str.contains("Handicap").astype(int)

    card["owner_type_label"] = [
        classify_owner_type(trainer, owner)[1]
        for trainer, owner in zip(matches["Trainer"], matches["Owner"])
    ]

    # Betfair SP does not exist before the off, and the selector neutralises
    # every system's bsp_range to an unbounded interval. A genuinely absent
    # value cannot be left here, because between() is False for NA and would
    # silently reject every runner rather than skip the test. Zero is used
    # rather than a plausible price: it satisfies the neutralised interval, and
    # if a band were ever applied by mistake it would match nothing instead of
    # quietly selecting on a fabricated price.
    card["bfsp_effective"] = NEUTRAL_BSP

    for column in features.columns:
        card[column] = features[column]

    card["headgear_change"] = [
        None if pd.isna(lto) else int(str(today_hg) != str(lto))
        for today_hg, lto in zip(card["headgear"], card["headgear_lto"])
    ]
    card["nr_lto"] = 0
    card["gelded"] = card.get("gelded", 0)

    log.info("Built card for %d runners (%d headgear uncertain)",
             len(card), int((~card["headgear_certain"]).sum()))
    return card
