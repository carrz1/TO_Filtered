"""Paths and shared settings for TO_Filtered.

This project depends on two sibling projects and modifies neither. Their paths
live here so that moving any of the three to a server is a one-file change.
"""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent

TO_PROJECT_ROOT = Path("E:/racing/AI/GitHub/TO_Project")
NEWTON_ROOT     = Path("E:/racing/AI/GitHub/HRB_dbase_NEWTON")

PRESETS_FILE = NEWTON_ROOT / "streamlit" / "subset2_presets.json"
OUTPUT_DIR   = PROJECT_ROOT / "output"
LOG_FILE     = PROJECT_ROOT / "to_filtered.log"

# subset_2 holds GB and Irish racing only. Runners from anywhere else can never
# resolve against it, so they are dropped at the source rather than surfacing
# later as unexplained failures.
SUPPORTED_REGIONS = ("GB", "IRE")

# The API suffixes all-weather fixtures ("Southwell (AW)") where the database
# stores the bare course name. Surface is carried separately in the racecard,
# so the suffix is redundant as well as inconsistent.
TRACK_NAME_SUFFIXES = (" (AW)",)


def normalise_track(name):
    if not name:
        return ""
    cleaned = str(name).strip()
    for suffix in TRACK_NAME_SUFFIXES:
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
    return cleaned
