# TO_Filtered — Changelog

All changes made to the project, newest first.

---


## 2026-12-30 — Today's jockey claim is now tested

- `todays_card.py` set every claim to 0, so presets filtering on today's claim (FLT001, NH026, NH046, NH052, NH053,
  NH056, NH058, MULT006) could never match. The claim is now read from the racecard's jockey name, e.g. "Jack Power(5)".
- Found when NH058 missed Cadell (14:53 Haydock).


## 2026-12-26 — NR LTO list collected in the morning

- The workbook's NR LTO tab is only filled by the 10pm run, so the morning page could not apply the nine presets that
  use it. New `hrb_nrlto.js` reads HRB shortcut 300 ("Non runner since last run") and the list is saved to
  `output/presets/<date>_nr_lto.txt`; `daily_presets.py` reads it. The skill now does this before every run.
- The page header now says "NO NR LTO DATA" when there is neither.
- 26 Dec rerun: 29 horses on the list; Reflect On Glory, Motazzen and Briefly now qualify for MULT005.

## 2026-12-26 — Point-to-point gaps no longer flagged as missing runs

- Dreal Deal and Everest The Brave were flagged "missing from HRB" although the database held the run named. The
  racecard's days since last run was shorter than the database's, most likely because it counts point-to-points. HRB
  does not (all 1,590 hunter chase runs from 2024 match the gap between rules runs).
- `daily_presets.py`: if the Racing API's latest result is already in the database, nothing is flagged and the
  database's days since last run is used for the preset filters. Dreal Deal 41 -> 122 days (dropped NH051), Everest
  The Brave 27 -> 46. `history.py` now returns `last_run`.

## 2026-12-22 — daily_presets: save the racecard, rerun past days

- Every live run now saves the racecard it used to `output/presets/<date>_card.csv`. The API serves today and tomorrow
  only, so this is what makes a past day re-runnable, e.g. after new presets are saved.
- New `--card <csv>` option. Running with `--file`/`--date` for a past day picks up that day's saved card
  automatically if it exists.
- **21 Dec rerun (for NH047 and NH048, new since the morning run):** that day had no saved card, so one was put together
  from the sources below.
  - Runners: TO_Project's `2026-12-21_runners.csv`.
  - Going: the first 21 Dec page, then filled across the meeting. Surface: "Standard" going means AW.
  - Handicap status: the HRB Race Type in the workbook's left-hand block (filled down each race).
  - Horse ID, jockey and DOB were left blank. They aren't used by the presets, but without the horse ID the stale note
    can't name a missing run.
  - The workbook had been re-saved at 22:08 with 49 horses (53 in the morning), so the rerun covers 49. 47 have at
    least one preset. NH047 matched 17 and NH048 matched 8.

## 2026-12-19 — Preset page: Sort by dropdown, checkbox spacing

- `daily_presets.py` page: new **Sort by** dropdown after the presets filter —
  Race Time (default; time then track), Horse (A-Z), No of Presets (most first,
  ties by race time). Sorting is in the page, so it works with search and filters.
- The "Only horses with presets" checkbox now sits next to its label; the gap came
  from the search box's 260px minimum width also applying to the checkbox.

## 2026-12-18 — daily_presets: say which run is missing for stale-history horses

When a horse's database history is behind the racecard (typically a run in
France / Hong Kong etc., which HRB does not hold), the page now says what the
Racing API reports its latest run was ("last ran Deauville (FR) 08 Aug - abroad,
not in HRB", or "missing from HRB" for a GB/IRE run), and marks every matched
preset that reads last-time-out or run-count fields as "last-time-out data
unreliable". Shown in the Excel as "Data warning". Tested by adding Poker
(Deauville 08 Aug) to a scratch copy of the workbook.

---

## 2026-12-18 — Fix: lone same-name namesake accepted as the horse's history

`history.select_identity` returned the only candidate for a name without checking
age, so a 2yo debutant (Father D) inherited an unrelated 1995-foaled namesake's
2003-04 career. Candidates whose foaling year is more than 2 years from the
racecard's are now rejected. `validate_history.py 2026-07-10`: career_runs
99.2% to 100%, dist_move 99.2% to 100%, rcode_lto 99.2% to 100%, best_3runs
98.2% to 99.0%, prev_tr 98.2% to 99.0%; no field got worse.
Also checked (no change needed): the Racing API serves jumps and flat/AW runs
alike in a horse's past results and its days-since-last-run, so LTO is not
code-restricted (338 DB runs checked, 0 missing jumps runs; 4 of 4 jumps-to-AW
runners' DSLR matched the database).

---

## 2026-12-18 — Fix: horses with apostrophes in their name read as debutants

`history.py` looked horses up by the racecard name as written, but hrb_newton
stores names with apostrophes and country suffixes removed ("Hes A Latchico",
"Rorys Gold"). Such horses found no history, were treated as first-timers and
fabricated qualifiers for the debut systems (affects the Flask app too). Added
`db_horse_name()` and used it for both the query and the lookup key. On
18.12.2026 it corrected He's A Latchico and Rory's Gold. Racing API's per-run
`jockey_claim_lbs` also confirmed `claim_lto` from the database (52/52 agree);
`daily_presets.py` no longer flags claim_lto as untested.

---

## 2026-12-18 — Daily preset matcher for the TO workbook (`daily_presets.py`)

New standalone script: reads the horse list from the day's TO workbook
(`E:\racing\<year>\TO\<mm Mon>\<dd.mm.yyyy> <Day>.xlsx`, "TO" sheet), joins each
horse to today's racecard (going, headgear, weight, OR, DSLR), rebuilds history
from `hrb_newton` and runs all saved S2 presets through `s2_filters.apply_filters`.
Writes a self-contained HTML page (horse by horse, presets underneath, each with
its required BSP band and backtest stats, Excel embedded as a download button)
and an `.xlsx` to `output/presets/`. BSP and year ranges neutralised as in
`selector.py`. Reuses `history.py`, `todays_card.py`, `selector.py`,
`pipeline.py` unchanged; nothing in TO_Project or HRB_dbase_NEWTON is modified
or written to. `nr_lto` is read from the workbook's NR LTO sheet (closes that
gap for this script only; the Flask app still hardcodes 0).
Skill: `ClaudeTO/.claude/skills/daily-preset-matches`. Launcher: `Run_Daily_Presets.bat`.
First run, 2026-12-18: 57 of 58 horses found on the card, 52 qualify for at least
one preset, 59 distinct presets matched, 67 out of season.

---

## 2026-10-29 — Ignore preset date fields when describing a system

The HRB_dbase_NEWTON dashboards now stamp each preset with `created`,
`created_window` (estimated, for older presets) and `last_saved`. These
describe the preset, not the horses it selects. `selector.active_filters()`
now skips them via `s2_filters.PRESET_META_KEYS`, so they don't appear as
filters in a system's detail box. `preset_to_filters` already ignored them,
so selections are unchanged (checked against all 144 presets).

---

## 2026-08-01 — Fix: PRESETS_FILE path broken by the dbase/streamlit split

`/api/selections` was returning 500 (`FileNotFoundError` on
`subset2_presets.json`). The 2026-07-31 note below said the
`HRB_dbase_NEWTON` reorganisation needed no change on this side, but that
was only true for `s2_filters.py` — `subset2_presets.json` itself moved into
`streamlit/` during the same split. `PRESETS_FILE` in `config.py` still
pointed at the old `HRB_dbase_NEWTON` root.

Fixed by updating `PRESETS_FILE` to `NEWTON_ROOT / "streamlit" /
"subset2_presets.json"`. Verified with a server restart and a 200 from
`/api/selections`.

---

## 2026-07-31 — Note: HRB_dbase_NEWTON reorganised into dbase/ and streamlit/

No code change on this side. `HRB_dbase_NEWTON` split its files into
`dbase/` (build/audit pipeline) and `streamlit/` (dashboards) folders for
organisation. `s2_filters.py` — the module this project imports directly
(`pipeline.py`, `selector.py`, `todays_card.py`, all via
`sys.path.insert(0, NEWTON_ROOT)` then `import s2_filters`) — deliberately
stayed at the `HRB_dbase_NEWTON` repo root rather than moving into either
subfolder, specifically so this cross-repo import wouldn't break. Verified
after the move: `import s2_filters` still resolves correctly, `NEWTON_ROOT`
in `config.py`/`migrate_presets.py` needs no change. Noting here in case
`HRB_dbase_NEWTON` ever gets reorganised again.

---

## 2026-07-30 — Show every connection, not just qualifiers; system stats and P/L-by-year in the detail box

**Every T-O connection is now on the page**, not only the ones that qualify
for a saved system. A non-qualifying horse gets one row with `System` and
`RequiredBSP` blank instead of being left off entirely. Makes this page a
superset of Connection Finder rather than a narrower view of it.

`pipeline.run()` now left-joins every connection against the qualifying
selections (previously an inner join, so non-qualifiers never appeared).
A horse qualifying for several systems still gets one row per system, as
before.

**The "show" detail box now reports a system's historical performance**,
not just what it filters on: Bets, Races, Winners, Win%, BSP P&L (£1) and
BSP ROI% — the same numbers S2 Explorer's own summary row shows for that
system — plus a small horizontal bar chart of P/L by year. Computed against
the system's real saved `bsp_range`/`year_range` (unlike the daily selector,
which neutralises both), so this reports the actual backtest, not today's
neutralised version of it.

Depends on two new pieces in `HRB_dbase_NEWTON/s2_filters.py`: `calc_pl`/
`compute_stats` (moved out of `S2_Explorer.py` so the two pages can never
report different numbers for the same system) and `load_snapshot()` (a
cached subset_2 Parquet snapshot shared with S2 Explorer, since computing a
system's full-history stats needs the whole table in memory). First run
after this change builds that cache if it doesn't already exist — a few
seconds once cached, longer the first time.

---

## 2026-07-27 — Project created

Brings together the three existing tools: the NEWTON database, the saved S2
Explorer systems, and Connection Finder. Takes today's trainer-owner
connections, rebuilds every backward-looking feature each runner would have if
its race were already in the database, and applies the saved systems to it.

### New files (this project)

| File | Purpose |
|---|---|
| `config.py` | Paths to the two sibling projects, supported regions, track-name normalisation. One file to change when anything moves to a server |
| `connections.py` | Runs the Connection Finder pipeline in process and takes the matcher's returned records. Filters to GB/IRE, normalises track names, joins back the race-level fields the pipeline discards (surface, going, region, race name) |
| `headgear.py` | Translates Racing API headgear codes to the database's headgear vocabulary. Combination table is derived by decomposing the database's own 16 values, so it cannot drift from what is stored |
| `history.py` | Rebuilds career runs, the NEWTON trainer-change columns and the whole last-time-out family from `hrb_newton`. Mirrors `NEWTON_Build.py`'s rules |
| `todays_card.py` | Maps today's racecard plus derived history into `subset_2`'s raw column shape |
| `selector.py` | Applies each in-season system through the shared engine. Neutralises `bsp_range` and `year_range`; reports the required BSP band rather than testing it |
| `pipeline.py` | Orchestrates the daily run end to end and writes the selections CSV |
| `app.py` | Flask server — routes and page template only, port 5001 |
| `app.js` | All JavaScript, served via the `/js` route |
| `validate_history.py` | Validation gate — rebuilds a past date's features and diffs every field against what the database actually stored |
| `migrate_presets.py` | One-off migration of legacy presets to the current S2 Explorer schema |
| `PROJECT_PLAN.md` | Design decisions and their reasoning |
| `PROJECT_BRIEFING.md` | Session context — how it works, how to run it, what is outstanding |

### Changes to sibling projects

| File | Change |
|---|---|
| `HRB_dbase_NEWTON/s2_filters.py` | **Created.** `apply_filters`, the group-labelling helpers, `add_derived_columns`, `filter_defaults` and `preset_to_filters` extracted from `S2_Explorer.py` so the dashboard and the daily selector share one filter engine. Reimplementing the rules here would let the two drift apart silently, so that a horse could be reported as qualifying for a system it would never have qualified for in a backtest |
| `HRB_dbase_NEWTON/S2_Explorer.py` | Now imports the above by name; local definitions removed. 1,592 lines to 1,176. Verified inert: all 35 presets return byte-identical row sets against a pre-refactor baseline, and the app runs headlessly through Streamlit's `AppTest` with zero exceptions |
| `HRB_dbase_NEWTON/subset2_presets.json` | Migrated (backup at `subset2_presets.backup-20260727-175011.json`). 70 changes across 24 presets, 0 warnings |
| `TO_Project/*` | **Unmodified.** Consumed as a library |

### Preset migration — what was wrong and what changed

24 of the 35 saved presets were written by earlier versions of S2 Explorer and
no longer loaded as saved. Two separate failure modes, both silent:

**Renamed or re-bucketed keys.** `_p_list`/`_p_slider` fall back to full-range
defaults for keys they do not recognise, so the restriction simply vanished.

| Legacy key | Migrated to | Presets |
|---|---|---|
| `age_range: [3, 7]` | `age: [3, 4, 5, 6, 7]` | 11 |
| `month_range: [4, 8]` | `months: [Apr..Aug]` | 3 |
| `distance_pills` | `distance_range` (contiguity verified against the real furlong universe) | 7 |
| `dm_groups` | `dist_move_groups` (coarse buckets expanded, `Drop` renamed `Down`) | 2 |
| `tongue_tie` | Folded into `headgear` | 5 |
| `handicap: Non-Handicap` | `rt_nh` (20 NH race types with `handicap = 0`, derived from the data) | 1 |

**Changed semantics under an unchanged key name.** The old headgear filter
matched substring flags (`blnk|h\+b`); the current one matches the exact
combination string. The vocabularies barely overlap and `_p_list` discards
unrecognised values, so four systems were filtering on something other than
what they claimed. Nothing flagged it because the key is still called
`headgear`.

| System | Was doing | Now |
|---|---|---|
| `FLAT 32 - JULY CHPs only` | No headgear filter at all — 16,827 rows | `CkPc`, `CkPc TT` — 2,264 rows |
| `AW 41 5F-6F 2+prevNEWTON` | No headgear filter — 256 rows | 15 values (everything bar `NONE`) — 1,177 rows |
| `FLAT 22 JUL-AUG 6.5F-8F` | `NONE` only, excluding the cheek-piece horses it targeted | `CkPc`, `CkPc TT`, `NONE`, `TT` |
| `FLAT 34 [no IRE] CHP/NONE` | `NONE` only | Same as above |

Also corrected: the old `NONE` option tested `has_headgear == 0`, and tongue tie
was not among the five garment flags, so old `NONE` admitted tongue-tie-only
horses where the current one does not.

**Consequence to be aware of:** the P&L used to judge these 24 systems was
computed under the broken filters. They are now filtering what they claim to,
but their historical numbers should be re-checked before the systems are trusted.

### Validation

`validate_history.py` rebuilds a past date's features from only the rows that
preceded it and diffs every field against what `hrb_newton` stored. Ground
truth, not inspection. Measured across four dates spanning two years (~1,500
runners): **97.5% of runners have every field correct**, per field 98% to 100%.

Three bugs were caught here that inspecting a day's output could never reveal:

| Bug | Effect | Result |
|---|---|---|
| History keyed on horse name alone | Different animals' careers spliced together | `career_runs` 94.8% to 99.0% |
| `headgear_lto` NULL coerced to `"NONE"` | Wrong headgear bucket on every runner | 35.5% to 100% |
| Trainer name formats | Phantom trainer changes | `prev_tr` 84.8% to 98.2% |

A fourth was caught by running the selector: `pd.NA.between(-inf, inf)` is
`False`, so neutralising `bsp_range` while leaving `bfsp_effective` absent
rejected every runner instead of skipping the test — and looked exactly like a
selective system finding nothing.

### Measured derivations

| Derivation | Accuracy | Notes |
|---|---|---|
| Handicap from race name | 100% National Hunt, 0 false positives overall | Flat is unreliable (88%) — sponsor-dominated titles. Flagged via `race_type_reliable` |
| Headgear code translation | 351 of 352 runners | Unreadable fragments flagged, not guessed |
| Trainer surname matching | Verified against all 3,779 distinct trainers | Every one carries the comma format; one particle surname (`De Giles, Ed`) |
