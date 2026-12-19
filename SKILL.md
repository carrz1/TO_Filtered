---
name: daily-preset-matches
description: Builds the daily "which S2 presets does each horse qualify for" webpage and Excel download from the day's TO workbook (E:\racing\<year>\TO\<month>\dd.mm.yyyy Day.xlsx). Use whenever the CEO says things like "run the presets on today's file", "which presets apply to today's horses", "preset matches", "check today's TO file against S2", "make the preset page", or invokes /daily-preset-matches. Runs E:\racing\AI\GitHub\TO_Filtered\daily_presets.py, which applies every saved subset_2 / S2 Explorer preset to each horse on the TO sheet through the shared s2_filters engine. BSP is never used as a filter (it does not exist pre-race) - each preset's BSP stipulation is shown instead. Today's racecard only (Racing API Basic plan), so run on the day of racing.
---

# Daily preset matches

For each horse on the day's TO workbook, lists every saved S2 Explorer preset
(`HRB_dbase_NEWTON\streamlit\subset2_presets.json`, codes AW/FLT/NH/MULT###)
it qualifies for, with the preset's required BSP band and backtest stats.

Output (in `E:\racing\AI\GitHub\TO_Filtered\output\presets\`):
- `YYYY-MM-DD_preset_matches.html` – self-contained page, search/filter by preset code,
  **Sort by** Race Time / Horse / No of Presets, "Only horses with presets" checkbox,
  **Download Excel** button (spreadsheet is embedded in the page)
- `YYYY-MM-DD_preset_matches.xlsx` – sheets: By horse, Horse x preset, Presets matched, Out of season

## How to run

1. Check the workbook exists: `E:\racing\<year>\TO\<mm Mon>\<dd.mm.yyyy> <Day>.xlsx`
   (day suffix varies - Tues/Thurs - the script matches on the date). The CEO
   may name a different file: pass it with `--file`.
2. Run from the project folder (takes ~75 s; needs the MySQL database up and
   must be run on the day of racing - racecards come live from the Racing API):

```
cd /d E:\racing\AI\GitHub\TO_Filtered
python daily_presets.py
```

   Options: `--file "<path to xlsx>"`, `--date YYYY-MM-DD`, `--no-open` (don't launch the browser).
   Run it with the Bash/PowerShell tool yourself - the CEO is a non-coder, don't hand them commands unless asked.
3. The script opens the page in the default browser. Report back, in plain English:
   how many horses were checked, how many qualify for at least one preset, the busiest
   horses, anything in the "Not found on today's racecard" banner (non-runners), and the
   paths of the page and Excel file.

## What it does (so you can answer questions)

- Horse list = the structured block on the right of the workbook's **TO** sheet.
- Racecard fields the workbook lacks (going, headgear, weight, OR, days since last run) come
  from The Racing API. Nothing is written to TO_Project's output.
- History features (career runs, trainer changes, last-time-out etc.) are rebuilt from
  `hrb_newton` (`history.py`), then every preset runs through `s2_filters.apply_filters` -
  the same function S2 Explorer uses, so a match here means what it means in a backtest.
- **BSP is not tested.** `bsp_range` and `year_range` are neutralised; the BSP band is
  shown on every line ("BSP must be: ...") for checking at the off.
- Presets restricted to months/weeks not including today are listed under "out of season".
- `nr_lto` is taken from the workbook's **NR LTO** sheet (empty sheet = no non-runners LTO).
- Backtest stats (bets, win %, BSP P&L, ROI) use the preset's real BSP band and years;
  cached in `output\presets\preset_stats_cache.json` and recomputed automatically when
  a preset changes or the S2 snapshot is rebuilt.

## Known limits (state them if relevant)

- Jockey claim LTO (`claim_lto`) is tested: it comes from hrb_newton and was cross-checked
  against the Racing API's per-run `jockey_claim_lbs` (endpoint `/v1/racecards/{horse_id}/results`,
  Basic plan) - 52 of 52 horses agreed on 2026-12-18. TODAY's claim (`claim`) is not on the
  pre-race racecard, so presets filtering on it are flagged "not fully tested". Presets filtering
  on class move (`rcm_groups`) can never match because class move isn't derived.
- Horse names: hrb_newton strips apostrophes ("Hes A Latchico"); history.py now normalises
  racecard names the same way (fixed 2026-12-18 - before that, apostrophe horses read as debutants).
- Flat handicap status is read from the race title and is unreliable (88%); NH is reliable.
- HRB holds GB/IRE racing only. If a horse's latest run was abroad (e.g. France), its database
  last-time-out figures are one run behind. The page flags this per horse ("last ran Deauville (FR)
  08 Aug - abroad, not in HRB") and marks affected presets "last-time-out data unreliable".
  rAPI is NOT code-restricted: it serves jumps and flat/AW runs alike (checked 2026-12-18).
- Badges on a horse: "first run" (debutant), "history may be stale" (database missing a
  recent run for it), "headgear unclear" (racecard code couldn't be mapped).
- The backtest figures are in-sample; the preset list is large, so treat P&L as a guide.
- If the database is behind (page header shows "Database current to ..."), history features
  for recent runs may be missing - results must be loaded first (see hrb-results-update).

## If it fails

- `FileNotFoundError` for the workbook: wrong date/path - ask the CEO or use `--file`.
- API/credential error: TO_Project's `.env` holds the Racing API login.
- MySQL connection error: the database service isn't running.
- Never edit `s2_filters.py` or the presets from this skill; this skill only reads them.
