"""Apply the saved systems to today's card.

Two of a system's saved settings describe the backtest rather than the horse and
must not be tested against today's runners:

  bsp_range   Betfair SP does not exist until the race is off. The band is
              reported alongside each selection so it can be applied by hand at
              the off, and the filter itself is neutralised rather than the data
              being given an invented price.

  year_range  A window over history. A system backtested to 2025 would
              otherwise reject every runner today for being in the wrong year.

Everything else is applied exactly as the dashboard applies it, through the
shared engine, so a selection here means the same thing it means in a backtest.
"""

import logging

import pandas as pd

import s2_filters

log = logging.getLogger(__name__)

NEUTRALISED = ("bsp_range", "year_range")


def describe_bsp(preset):
    low, high = preset.get("bsp_range", [None, None])
    if low is None:
        return ""
    if high is None or high >= 1000:
        return "{:.2f}+".format(low + 0.01)
    return "{:.2f} - {:.2f}".format(low + 0.01, high)


def in_season(preset, today):
    """Whether a system's month and week windows include today.

    A system restricted to July has nothing to say in January, and reporting it
    as skipped is more honest than reporting it as having found nothing.
    """
    months = preset.get("months") or []
    if months:
        month_numbers = {s2_filters.MONTH_NUM[m] for m in months
                         if m in s2_filters.MONTH_NUM}
        if month_numbers and today.month not in month_numbers:
            return False, "month window {}".format(", ".join(months))

    week_range = preset.get("week_range")
    if week_range:
        week = today.isocalendar().week
        if not (week_range[0] <= week <= week_range[1]):
            return False, "week window {}-{}".format(*week_range)

    return True, ""


def run(card, presets, today, headgear_vocabulary):
    """Return (selections, skipped) for every system against today's card."""
    selections = []
    skipped = []

    for name, preset in presets.items():
        active, reason = in_season(preset, today)
        if not active:
            skipped.append({"System": name, "Reason": reason})
            continue

        for_today = dict(preset)
        for key in NEUTRALISED:
            for_today.pop(key, None)

        filters = s2_filters.preset_to_filters(for_today, card, headgear_vocabulary)
        for key in NEUTRALISED:
            filters[key] = [float("-inf"), float("inf")]

        qualified = s2_filters.apply_filters(card, filters)
        for index in qualified.index:
            selections.append({
                "index": index,
                "System": name,
                "RequiredBSP": describe_bsp(preset),
            })

    log.info("%d system(s) run, %d skipped out of season, %d selection(s)",
             len(presets) - len(skipped), len(skipped), len(selections))
    return pd.DataFrame(selections), pd.DataFrame(skipped)


def active_filters(preset):
    """The settings a system actually restricts on, for display.

    Neutralised settings are reported separately rather than hidden, so it is
    always clear which parts of a system were not tested.
    """
    ignored = {"commission", *s2_filters.PRESET_META_KEYS}
    neutral = ("", [], None, "Both", "All", "All horses", False)

    applied = {}
    for key, value in preset.items():
        if key in ignored or key in NEUTRALISED or value in neutral:
            continue
        applied[key] = value
    return applied
