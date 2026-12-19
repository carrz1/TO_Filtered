# TO_Filtered — Session Briefing

A reference document to bring Claude up to speed at the start of each session.

---

## What This Project Does

Connection Finder finds today's trainer-owner connections but works in
isolation. S2 Explorer holds 35 saved filter systems proven against millions of
historical rows, but only ever looks backwards.

This project joins them. For each of today's connections it rebuilds every
backward-looking feature the horse would have if today's race were already in
the database — career runs, trainer-change history, last-time-out figures — then
applies the saved systems to today's card. Output is a web page listing each
qualifying horse, the system it qualified under, and the filters that were
applied.

---

## Project Location

```
E:\racing\AI\GitHub\TO_Filtered
```

Depends on two sibling projects, and modifies only the one noted below:

| Project | Path | Used for |
|---|---|---|
| Connection Finder | `E:\racing\AI\GitHub\TO_Project` | Today's runners and trainer-owner matches. **Unmodified** |
| NEWTON / S2 Explorer | `E:\racing\AI\GitHub\HRB_dbase_NEWTON` | `hrb_newton` history, saved systems, shared filter engine. `s2_filters.py` added, `S2_Explorer.py` refactored to import it |

---

## Daily Workflow

```
Step 1 — update the results database as usual (this project reads it, never writes to it)

Step 2 — open a cmd window and run:
cd E:\racing\AI\GitHub\TO_Filtered

Step 3 — start the server, either by double-clicking run.bat or with:
python app.py

Step 4 — open http://localhost:5001 and click "Run Today"
```

The server keeps its window occupied while running. If the command prompt comes
back, it has stopped and the error is on screen above it. `run.bat` pauses on
exit so a startup error stays visible rather than the window closing on it.

The run takes 20 to 30 seconds: it fetches racecards, rebuilds history for every
runner, and applies every in-season system. Selections are also written to
`output\YYYY-MM-DD_selections.csv`.

### Daily preset matcher (added 2026-12-18)

A second, standalone way to use the same engine, driven by the day's TO workbook
instead of the connection finder. Double-click `Run_Daily_Presets.bat`, or:

```
cd E:\racing\AI\GitHub\TO_Filtered
python daily_presets.py
```

It reads `E:\racing\<year>\TO\<mm Mon>\dd.mm.yyyy Day.xlsx`, joins each horse to
today's racecard, rebuilds history, applies every saved preset in season through
`selector.py`, and writes `output\presets\<date>_preset_matches.html` and `.xlsx`
(BSP shown as each preset's stipulation, never tested). Options: `--file`,
`--date`, `--no-open`. The Claude skill `/daily-preset-matches` wraps it. Today's
racecard only (Basic plan), so run on the day of racing.

Horses whose database history is behind the API (a foreign run HRB does not hold,
or a missing GB/IRE run) get a data-warning note, and matched presets that use
last-time-out fields are marked unreliable.

To run the main app without the web interface:

```
python -c "import pipeline; pipeline.configure_logging(); print(pipeline.run()['meta'])"
```

Port 5001 is used deliberately so Connection Finder can stay running on 5000.
If the browser shows stale content after a restart:

```
netstat -ano | findstr :5001
taskkill /PID <number from above> /F
```

---

## How The Pipeline Works

1. `connections.py` runs the Connection Finder pipeline in process and takes the
   matcher's **returned records**. The matches CSV is a human-readable report
   with section banners and a summary block; parsing it back would ingest those
   as data rows. Racecards are fetched once and reused so the race-level fields
   the pipeline discards are still available.
2. Runners outside GB and Ireland are dropped, and track names normalised
   (`Southwell (AW)` to `Southwell`).
3. `history.py` rebuilds career runs, the NEWTON trainer-change columns and the
   last-time-out family from `hrb_newton`.
4. `todays_card.py` maps the racecard plus that history into `subset_2`'s raw
   column shape, translating headgear codes and classifying owner type.
5. `s2_filters.add_derived_columns` builds the grouping columns — the same
   function S2 Explorer uses.
6. `selector.py` applies every in-season system through `s2_filters.apply_filters`.

---

## Key Design Decisions

### The filter logic is never reimplemented

`apply_filters` lives in `HRB_dbase_NEWTON/s2_filters.py` and both apps import
it. Today's runners are reshaped to look like database rows and passed through
that one function. If the daily selector's logic ever drifted from the
backtester's, the tool would silently report horses as qualifying for systems
they would never have qualified for.

### History comes from `hrb_newton`, not `subset_2`

`subset_2` is filtered to rows with owner data. It covers only about a fifth of
a typical card (69 of 352 runners on the day this was built) where `hrb_newton`
covers 328. Using it would make most runners look like debutants and fabricate
qualifiers for the debut systems.

Systems are still *defined* against `subset_2` behaviour — only the horse
history lookup uses `hrb_newton`.

### Betfair SP is stated, never tested

Every system sets a `bsp_range`, and BSP does not exist until the race is off.
The selector neutralises the band on a copy of the system and reports it in the
**Req. BSP** column for manual application at the off.

`bfsp_effective` is set to `0.0` rather than a plausible price: it satisfies the
neutralised interval, and if a real band were ever applied by mistake it matches
nothing instead of quietly selecting on an invented price.

`year_range` is neutralised for the same reason — it describes the backtest
window, and a system backtested to 2025 would otherwise reject every runner today.

### Debutants are read from the API, never inferred from a database miss

A true first-timer legitimately has `days_group = "First Run"`,
`cr_group = "Debut 0"` and every `*_lto` field NULL, and `apply_filters` already
handles that correctly. But "no database history" must never be conflated with
"debutant" — a foreign raider or a name-collision miss would otherwise fabricate
qualifiers for the FTO systems. First-time-out status comes from the racecard
(blank last-run figure), not from absence in the database.

### Horse identity

`hrb_newton` identifies a horse by `(horse_name, bred, name_reused)`. A racecard
carries no `name_reused`, so identity is resolved from breeding region, then
foaling year, then most recent activity. Keying on name alone splices two
animals' careers together and corrupts career runs, the trainer timeline and
every last-time-out field at once.

---

## Validation

`validate_history.py` is the gate. It rebuilds a past date's features using only
the rows that preceded it and diffs every field against what the database
actually stored.

```
python validate_history.py 2026-07-10
```

Current standing across four dates spanning two years (~1,500 runners):
**97.5% of runners have every field correct**; per field 98% to 100%.

Run this after any change to `history.py`. Inspecting a day's output cannot
catch a systematic error, because there is nothing to check it against.

---

## Known Gaps

| Field | Systems affected | Status |
|---|---|---|
| `nr_lto` | 4 | Hardcoded to 0, so `NR LTO`, `FLAT UK NR LTO` and both `FLAT NR LTO 3YO & 4YO` systems currently cannot select. `NEWTON_Build.build_nr_lto` sources it from the NR LTO Excel plus `race_runner` — derivable, not free |
| `claim` | 2 | Today's claim is not on the pre-race racecard (Basic plan). Flagged `claim_known = False`. The previous run's claim (`claim_lto`) is available via `/v1/racecards/{horse_id}/results` and agreed with the database for 52 of 52 horses on 2026-12-18 |
| `race_class_move` | 1 | Needs the Irish class tier from `NEWTON_Build.build_race_class_move`, which is a population-level k-means fit |
| `race_sex` | 0 | Defaults to `"Mixed"`, not derived. No system uses it |

The page shows **"Not tested: ..."** in a system's detail box whenever it relies
on one of these, so a selection is never read as more thoroughly checked than it
actually was.

---

## Known Issues and Decisions

- The residual 1-2% error in `prev_tr` and `runs_prev_tr` is a long tail with no
  exploitable structure. It was tested for concentration on ambiguous horse
  identities and does not concentrate there (4% error on ambiguous rows against
  2.4% elsewhere, only 12% of all errors), so there is no useful subset to flag.
- Handicap status is derived from the race title. Measured at 100% for National
  Hunt with zero false positives overall, but only 88% on the Flat, where many
  handicaps are named after a sponsor and nothing else. `race_type_reliable`
  marks this; only one system currently filters on race type, and it is a
  National Hunt system.
- `FLAT AUGUST` has no month restriction saved despite its name. Its legacy
  `month_range` was already full-range, so nothing was lost in migration — it
  was never there. `FLAT AUGUST 1` does carry August and skips correctly.
- The 24 migrated systems now filter what they claim to, but the P&L used to
  judge them was computed under the broken filters. Re-check their historical
  numbers before trusting them.
- JavaScript lives in `app.js`, served via the `/js` route, never embedded in a
  Python string — same rule as Connection Finder.
- The pipeline runs synchronously inside the Flask request, so the browser may
  appear to hang for 20 to 30 seconds. This is normal.
- This project only ever reads the database.
- Names are matched the way `hrb_newton` stores them: letters and spaces only
  (`db_horse_name()` in `history.py`), so apostrophe names such as He's A
  Latchico are no longer read as debutants. `select_identity` also rejects a
  namesake whose foal year is more than 2 years from the racecard's.
- The Racing API is not restricted by race code: jumps and flat/AW runs are
  served alike and its days-since-last-run ignores code (tested 2026-12-18, 441
  of 444 runners agree with the database). Disagreements were foreign runs and
  name collisions, not code differences.

---

## Next Steps

1. Close the `nr_lto` gap — the largest of the four, affecting four systems.
2. Re-check the P&L of the 24 migrated systems in S2 Explorer and retire any
   that do not stand up now they filter correctly.
3. Decide whether `race_sex` should be derived from the race title or given an
   explicit unestablished flag like the other gaps.
4. Server deployment: credentials are already config-driven; `app.py` needs a
   production server rather than Flask's built-in one.
