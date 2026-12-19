# TO_Filtered — Project Plan

Applies the saved S2 Explorer filter systems to today's trainer-owner connections.

---

## What This Project Does

Connection Finder (`TO_Project`) finds today's trainer-owner connections but works in
isolation. S2 Explorer (`HRB_dbase_NEWTON`) holds 35 saved filter systems proven against
411,632 historical rows in `subset_2`, but only ever looks backwards.

This project joins them: it takes today's connections, reconstructs for each runner every
feature that `subset_2` holds for a historical runner, and applies the saved filter systems
to today's card. Output is a web page listing each qualifying horse, the system it qualified
under, and the filters that were applied.

---

## Source Projects

| Project | Path | Used for |
|---|---|---|
| Connection Finder | `E:\racing\AI\GitHub\TO_Project` | Today's runners and trainer-owner matches |
| NEWTON / S2 Explorer | `E:\racing\AI\GitHub\HRB_dbase_NEWTON` | `subset_2` history, `subset2_presets.json`, filter engine |

Paths live in config. Neither source project is modified except for the Phase 1 refactor.

---

## Core Design Principle

**The filter logic is never reimplemented.**

`apply_filters()` is extracted from `S2_Explorer.py` into a shared module that both apps
import. Today's runners are reshaped into a DataFrame with the same columns and the same
semantics as a `subset_2` row, then passed through that one shared function.

If the daily selector's logic ever drifts from the backtester's, the tool silently lies
about which systems a horse qualifies for. A shared engine makes that drift impossible.

---

## Data Sources Per Field

| Source | Fields |
|---|---|
| Racing API (today's racecard) | time, track, class, distance, field size, age, sex, bred, trainer, owner, headgear, DSLR, OR, weight, **surface, going, sex restriction, age band** |
| Today's date | year, month, day of week, week number |
| `hrb_newton` history | career runs, `prev_tr`, `runs_tr`, `runs_prev_tr`, `trainer_returned`, `dist_move`, best 3/5/10, class move, gelded run count, all `*_lto` fields |
| `owner_classifier` | owner type label |
| Not obtainable pre-race | `bfsp_effective`, jockey claim (Basic API plan carries no jockey) |

### History comes from `hrb_newton`, not `subset_2`

`subset_2` is `hrb_results` filtered to rows that have owner data. That makes it
the right set for *validating* a system, but the wrong one for reconstructing a
horse's past: it holds 411,632 rows against `hrb_newton`'s 2,855,479, and covers
only **69 of today's 352 runners** where `hrb_newton` covers **328**.

Deriving history from `subset_2` would leave roughly 80% of the card looking
like first-time-out runners, fabricating qualifiers for exactly the systems that
target debutants. `hrb_newton` carries every expansion column the filters need
except `owner_type_label`, which is classified from today's owner string anyway.

The systems are still *defined* against `subset_2` behaviour -- only the horse
history lookup uses `hrb_newton`.

---

## Resolved Design Decisions

### Betfair SP

Every one of the 35 systems sets a `bsp_range`, and most carry a real lower bound. BSP does
not exist until the race is off, so it cannot be tested in the morning.

The app rewrites `bsp_range` to unbounded on a **copy** of each preset before filtering, and
carries the original band through to the display as a "Required BSP" column. The data is
never fudged to make a filter pass — the untested filter is shown explicitly so the price
can be applied manually at race time.

### First-time-out runners

Debutants are a legitimate target of several systems (`FLAT 21 FTO JULY`, `NH UK DEBUT`,
`NH 50 UK FTO 1-7DSLR`), not a missing-data problem. A true debutant genuinely has
`days_group = "First Run"`, `cr_group = "Debut 0"`, `prev_tr = 0` and every `*_lto` field
NULL. `apply_filters()` already handles this correctly: `.isin()` on NaN is False, so
systems requiring last-time-out data exclude them and FTO systems pick them up.

**"No DB history" must never be conflated with "debutant."** A foreign raider or a
name-collision miss would otherwise fabricate qualifiers for the FTO systems. First-time-out
status is therefore read from the **API** (empty form, null `last_run`), not from absence in
the database. A horse the API says has run but the database cannot resolve is marked
`UNRESOLVED` and excluded with a stated reason.

### Database freshness

`subset_2` runs roughly a day behind; results are loaded each morning. The app checks
`MAX(racedate)` on startup and reports the gap.

The history query **must not** carry `WHERE bfsp_effective IS NOT NULL` (as `load_data()` in
S2 Explorer does). BFSP for the previous day lands around 10am; a row loaded before then has
no price. Excluding it would silently push the last-time-out chain back one run, so a horse
that ran yesterday would have its run-before-last treated as last time out — wrong
`dist_move`, wrong `headgear_lto`, wrong `placing_lto`, with no error raised.

S2 Explorer keeps the predicate: it computes P&L, and a row with no price has no profit and
loss. Two queries, two purposes.

### System selection

All 35 systems run daily. Systems whose month or week window excludes today are skipped
automatically and reported as skipped rather than silently omitted.

---

## Build Phases

### Phase 0 — Preset migration

24 of the 35 presets were saved by earlier versions of S2 Explorer and no longer load as
saved. Two distinct problems:

1. **Renamed or re-bucketed keys** — `age_range`, `month_range`, `distance_pills`,
   `dm_groups`, `tongue_tie`, `handicap`. `_p_list`/`_p_slider` fall back to full-range
   defaults for keys they do not recognise, so these restrictions are silently dropped.
2. **Changed semantics under an unchanged key name** — `headgear`. The old filter matched
   substring flags (`blnk|h\+b`); the current one matches the exact combination string. The
   two vocabularies barely overlap, and `_p_list` discards unrecognised values.

Original intent is recoverable from the JSON, since the old values are still present and
merely unread. Migration is dry-run first and produces a full before/after diff.

### Phase 1 — Extract `s2_filters.py`

Move `apply_filters()` and the group-labelling helpers out of `S2_Explorer.py` into a shared
module; S2 Explorer imports them back. Pure refactor, no behaviour change, verified by
diffing P&L across several presets before and after.

### Phase 2 — `todays_card.py`

Reconstruct every derived feature for today's runners from the API card plus DB history.

### Phase 2b — Validation gate (`validate_history.py`)

Rebuilds a past date's features from only the rows preceding it and diffs every field
against what `hrb_newton` actually stored. Ground truth, not inspection.

Measured across four dates spanning two years (~1,500 runners): **97.5% of runners have
every field correct**; per field, 98% to 100%.

Three bugs were caught here that inspecting a day's output could never have revealed:

| Bug | Effect | After |
|---|---|---|
| History keyed on horse name alone | Different animals' careers spliced together | `career_runs` 94.8% -> 99.0% |
| `headgear_lto` NULL coerced to `"NONE"` | Wrong headgear bucket for every runner | 35.5% -> 100% |
| Trainer name formats (`(Jnr)`, joint licences, `Herrington,M`) | Phantom trainer changes | `prev_tr` 84.8% -> 98.2% |

The remaining 1-2% is a long tail, not a systematic cause. It was tested for concentration
on ambiguous horse identities and does not concentrate there (4% error on ambiguous rows vs
2.4% elsewhere, only 12% of all errors), so there is no useful subset to flag. Chasing it
further has poor returns for a screening tool; revisit only if a system's daily output looks
wrong in a way that traces back to these fields.

### Phase 3 — Selector

Freshness check, seasonality skip, run every in-season system, emit one row per
horse x qualifying system.

### Phase 4 — Flask UI

Same house style as Connection Finder — all JavaScript in a separate `.js` file served via
its own route, never embedded in a Python string.

```
Time  Track  Horse           Trainer      Owner            M   System              Req. BSP
14:15 Ayr    Little Lady K.  K. R. Burke  Nick Bradley...  OK  FLAT 34 JULY 6YO+   10.01-99.9  [>]
```

`[>]` expands the full active filter list for that system in plain English. Toggle to group
by race time or by system. CSV download.

### Phase 5 — Server preparation

Direct MySQL rather than the parquet snapshot, config-driven credentials, gunicorn.

---

## Known Constraints

- Today's jockey claim is not on the pre-race racecard (Basic plan); 2 systems use it. The previous run's claim is available from the per-horse results endpoint.
- Horse identity is matched by name. `subset_2` carries a `name_reused` column and the
  project has name-collision audits, so this is a known hazard requiring care.
- Of 49 matches on 2026-07-27, 39 resolved to `subset_2` history and 10 were genuine
  debutants.
