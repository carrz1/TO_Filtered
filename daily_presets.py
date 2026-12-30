"""Daily preset matcher: which saved S2 presets does each horse in the TO file qualify for?

Reads the horse list from the day's TO workbook (the "TO" sheet, right-hand
block), joins each horse to today's racecard for the fields the workbook lacks
(going, headgear, weight, rating, days since last run), rebuilds each horse's
history from hrb_newton, and runs every saved S2 preset through the SAME shared
engine S2 Explorer uses (s2_filters.apply_filters).

Betfair SP is never tested -- it does not exist before the off. Each preset's BSP
band is reported alongside the match for manual application.

Outputs (written to output/presets/):
    YYYY-MM-DD_preset_matches.html   self-contained page with the Excel embedded
    YYYY-MM-DD_preset_matches.xlsx   the same data as a spreadsheet

Usage:
    python daily_presets.py                      # today's date, auto-find the TO file
    python daily_presets.py --file "E:\\...\\18.12.2026 Fri.xlsx"
    python daily_presets.py --no-open            # do not launch the browser
"""

import argparse
import base64
import datetime as dt
import hashlib
import html
import json
import logging
import re
import sys
import webbrowser
from pathlib import Path

import openpyxl
import pandas as pd

from config import NEWTON_ROOT, OUTPUT_DIR, PRESETS_FILE, PROJECT_ROOT, TO_PROJECT_ROOT, normalise_track

sys.path.insert(0, str(NEWTON_ROOT))
sys.path.insert(0, str(TO_PROJECT_ROOT))

import API_pipeline          # noqa: E402  (Connection Finder, used as a library)
import history               # noqa: E402
import pipeline              # noqa: E402  (reuses make_engine / describe_system / labels)
import s2_filters            # noqa: E402
import selector              # noqa: E402
import todays_card           # noqa: E402
from connections import _horse_lookup, _race_lookup  # noqa: E402

log = logging.getLogger("daily_presets")

TO_ROOT = Path("E:/racing")
PRESET_DIR = OUTPUT_DIR / "presets"
STATS_CACHE = PRESET_DIR / "preset_stats_cache.json"

# Filters this tool cannot evaluate faithfully from a racecard. A preset that
# restricts on one of these is still run, but its matches carry a warning (or,
# for class move, cannot match at all because the value is never derived).
# Claim LTO is NOT here: it comes from hrb_newton and was cross-checked against
# the Racing API's per-run jockey_claim_lbs (52 of 52 horses agreed, 2026-12-18).
UNVERIFIED = {
    "claim": "today's jockey claim is not on this saved racecard",
    "rcm_groups": "class move is not derived, so this preset cannot match",
}


# ---------------------------------------------------------------- the workbook

def find_to_file(day):
    folder = TO_ROOT / str(day.year) / "TO" / day.strftime("%m %b")
    # Day suffixes vary ("Tues", "Thurs"), so match on the date prefix only.
    prefix = day.strftime("%d.%m.%Y")
    hits = [p for p in folder.glob(prefix + "*.xlsx") if not p.name.startswith("~$")]
    if not hits:
        raise FileNotFoundError("No TO workbook for {} in {}".format(prefix, folder))
    return hits[0]


def date_from_filename(path):
    m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", Path(path).name)
    return pd.Timestamp(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None


def read_to_sheet(path):
    """The structured block on the right of the TO sheet: one row per connection."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = list(wb["TO"].iter_rows(values_only=True))
    header = rows[0]
    # The sheet holds two blocks; the structured one starts at the second 'Time'.
    starts = [i for i, v in enumerate(header) if v == "Time"]
    if len(starts) < 2:
        raise ValueError("TO sheet: could not find the structured block (second 'Time' column)")
    s = starts[1]
    names = ["Time", "Track", "Dist", "Class", "Type", "SoF", "Horse", "Age", "Sex", "Bred", "Trainer"]
    frame = []
    for r in rows[1:]:
        if not r[s + 6]:
            continue
        rec = dict(zip(names, r[s:s + len(names)]))
        rec["Owner"] = r[s + 13] if len(r) > s + 13 else ""
        t = rec["Time"]
        rec["Time"] = t.strftime("%H:%M") if hasattr(t, "strftime") else str(t)
        frame.append(rec)

    nr_lto = set()
    if "NR LTO" in wb.sheetnames:
        for r in wb["NR LTO"].iter_rows(min_row=2, values_only=True):
            if r[7]:
                nr_lto.add(norm_name(r[7]))
    return pd.DataFrame(frame), nr_lto


def norm_name(name):
    name = re.sub(r"\s*\([A-Za-z]{2,3}\)\s*$", "", str(name or ""))
    return re.sub(r"[^a-z0-9]", "", name.lower())


# ------------------------------------------------------------- today's racecard

def fetch_card_runners():
    """Every runner on today's GB/IRE racecards, plus race- and horse-level extras.

    Nothing is written to Connection Finder's output folder.
    """
    username, password = API_pipeline.load_credentials()
    racecards = API_pipeline.fetch_racecards(username, password)
    racecards = [r for r in racecards if r.get("region") in ("GB", "IRE")]
    completed, starters = API_pipeline.fetch_starters(username, password)
    runners = pd.DataFrame(API_pipeline.flatten_runners(racecards, completed, starters))
    races, horses = _race_lookup(racecards), _horse_lookup(racecards)
    runners["Track"] = runners["Track"].apply(normalise_track)
    extra_r = pd.DataFrame([races.get((t, tm), {}) for t, tm in zip(runners["Track"], runners["Time"])])
    extra_h = pd.DataFrame([horses.get((t, tm, h), {}) for t, tm, h
                            in zip(runners["Track"], runners["Time"], runners["Horse"])])
    return pd.concat([runners.reset_index(drop=True), extra_r, extra_h], axis=1)


def join_to_card(to_rows, card_runners):
    """Attach racecard fields to each workbook horse. Returns (matched, unmatched)."""
    card_runners = card_runners.copy()
    card_runners["_key"] = [(t.lower(), tm, norm_name(h)) for t, tm, h
                            in zip(card_runners["Track"], card_runners["Time"], card_runners["Horse"])]
    by_key = {rec["_key"]: rec for rec in card_runners.drop_duplicates("_key").to_dict("records")}

    keep, missing = [], []
    for i, r in to_rows.iterrows():
        key = (normalise_track(r["Track"]).lower(), r["Time"], norm_name(r["Horse"]))
        if key in by_key:
            rec = dict(by_key[key])
            # The workbook is the source of truth for who the horse is; the
            # card supplies only what the workbook lacks.
            for col in ("Owner", "Trainer"):
                if r.get(col):
                    rec[col] = r[col]
            keep.append(rec)
        else:
            missing.append(r.to_dict())
    return pd.DataFrame(keep), pd.DataFrame(missing)


# ------------------------------------------------------------------ preset stats

def preset_stats(code_name, preset, snapshot, snap_stamp):
    """Backtest stats for a preset (real bsp_range/year_range applied), cached."""
    sig = hashlib.md5(json.dumps(preset, sort_keys=True).encode()).hexdigest() + snap_stamp
    cache = json.loads(STATS_CACHE.read_text()) if STATS_CACHE.exists() else {}
    hit = cache.get(code_name)
    if hit and hit["sig"] == sig:
        return hit["stats"]
    stats, _ = pipeline.compute_system_stats(preset, snapshot)
    stats = {k: float(v) for k, v in stats.items()}
    cache[code_name] = {"sig": sig, "stats": stats}
    STATS_CACHE.write_text(json.dumps(cache))
    return stats


# ------------------------------------------------- horses whose history is behind

# Filters that read the horse's most recent run (or count its runs). When the
# database is missing that run, these are computed from the wrong race.
LTO_FILTERS = {
    "dist_move_groups", "best_3_groups", "best_5_groups", "best_10_groups",
    "race_sex_lto", "rcode_lto", "headgear_lto", "headgear_change", "claim_lto",
    "direction_lto", "runners_lto_range", "placing_lto_groups", "dist_beaten_groups",
    "rcm_groups", "nr_lto", "cr_groups", "runs_tr_groups", "runs_prev_groups",
    "prev_tr_groups", "trainer_returned",
}
LTO_WARNING = "last-time-out data unreliable (horse's latest run is not in HRB)"


def missing_run_note(horse_id, day, last_run):
    """What the Racing API says the horse's latest run was, for a stale horse.

    Returns None when the database already holds that run. The racecard's days
    since last run was then counting something that is not a run under Rules
    (most likely a point-to-point), so nothing is missing.

    HRB holds GB and Irish racing only, so a run in France, Hong Kong etc. never
    reaches hrb_newton and every last-time-out figure is one run behind.
    """
    try:
        import requests
        from requests.auth import HTTPBasicAuth
        username, password = API_pipeline.load_credentials()
        resp = requests.get("https://api.theracingapi.com/v1/racecards/{}/results".format(horse_id),
                            auth=HTTPBasicAuth(username, password), params={"limit": 10}, timeout=30)
        resp.raise_for_status()
        prior = [r for r in resp.json().get("results", []) if r["date"] < str(day.date())]
        if not prior:
            return "history may be stale"
        r = max(prior, key=lambda x: x["date"])
        if r["date"] <= str(last_run.date()):
            return None
        when = pd.Timestamp(r["date"]).strftime("%d %b")
        course = re.sub(r"\s*\([A-Za-z]{2,3}\)\s*$", "", r.get("course", ""))
        if r.get("region") in ("GB", "IRE"):
            return "last ran {} {} - missing from HRB".format(course, when)
        return "last ran {} ({}) {} - abroad, not in HRB".format(course, r.get("region"), when)
    except Exception as exc:  # the page must still build if the API hiccups
        log.warning("Could not look up latest run for %s: %s", horse_id, exc)
        return "history may be stale"


def read_nr_lto_file(day):
    """HRB's "Non runner since last run" list, saved by the morning run (hrb_nrlto.js).

    The workbook's NR LTO tab is only filled by the 10pm run, after racing.
    Returns None if there is no complete list for the day.
    """
    path = PRESET_DIR / "{}_nr_lto.txt".format(day.date())
    if not path.exists():
        return None
    lines = [l.strip() for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not lines or lines[0] != "HRB_NRLTO" or lines[-1] != "END":
        log.warning("%s is incomplete - ignored", path.name)
        return None
    return {norm_name(l.split("~")[-1]) for l in lines[1:-1]}


# --------------------------------------------------------------------- the run

def load_card(path):
    """A racecard saved by an earlier run (or assembled by hand for a past day)."""
    card = pd.read_csv(path, dtype=str, keep_default_na=False)
    log.info("Racecard from file %s (%d runners) - not the live API", Path(path).name, len(card))
    return card


def run(workbook, day, card_path=None):
    to_rows, nr_lto_names = read_to_sheet(workbook)
    hrb_nr_lto = read_nr_lto_file(day)
    nr_lto_known = hrb_nr_lto is not None or bool(nr_lto_names)
    nr_lto_names = set(nr_lto_names) | (hrb_nr_lto or set())
    if not nr_lto_known:
        log.warning("NO NR LTO DATA for %s - presets using it are not reliable", day.date())
    log.info("TO sheet: %d horses", len(to_rows))

    if card_path:
        card_runners = load_card(card_path)
    else:
        card_runners = fetch_card_runners()
        # Keep the card: the API serves today only, so this is the only way to
        # rerun a past day later (e.g. after new presets are added).
        PRESET_DIR.mkdir(parents=True, exist_ok=True)
        saved = PRESET_DIR / "{}_card.csv".format(day.date())
        card_runners.to_csv(saved, index=False)
        log.info("Racecard saved to %s", saved.name)
    matches, unmatched = join_to_card(to_rows, card_runners)
    log.info("Joined to racecard: %d matched, %d not found", len(matches), len(unmatched))
    if matches.empty:
        raise RuntimeError("None of the workbook's horses were found on today's racecards.")
    matches = matches.reset_index(drop=True)

    engine = pipeline.make_engine()
    try:
        features = history.build(engine, matches, day)
        # A racecard gap shorter than the database's is either a run HRB does not
        # hold (flag it) or a point-to-point (not a run: use the database's gap, as
        # HRB and therefore every backtest does).
        stale_notes = {}
        for idx in features.index[features["history_stale"].astype(bool)]:
            last_run = features.loc[idx, "last_run"]
            note = missing_run_note(matches.loc[idx, "HorseId"], day, last_run)
            if note is None:
                days = (day.date() - last_run.date()).days
                log.info("%s: database is current; days since last run %s -> %d",
                         matches.loc[idx, "Horse"], matches.loc[idx, "DSLR"], days)
                matches.loc[idx, "DSLR"] = str(days)
                features.loc[idx, "history_stale"] = False
            else:
                stale_notes[idx] = note
                log.info("Stale history: %s - %s", matches.loc[idx, "Horse"], note)
        card = todays_card.build(engine, matches, features, day)
        headgear_vocab = [r[0] for r in engine.connect().execute(pipeline.text(
            "SELECT DISTINCT headgear FROM hrb_newton WHERE headgear IS NOT NULL")).fetchall()]
        snapshot = s2_filters.load_snapshot(engine)
        latest = pipeline.database_freshness(engine)
    finally:
        engine.dispose()

    # nr_lto comes from the workbook's own NR LTO sheet (empty sheet = none).
    card["nr_lto"] = [int(norm_name(h) in nr_lto_names) for h in matches["Horse"]]

    card = s2_filters.add_derived_columns(card)
    presets = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
    selections, skipped = selector.run(card, presets, day, headgear_vocab)

    PRESET_DIR.mkdir(parents=True, exist_ok=True)
    snap_stamp = str(int(s2_filters.SNAPSHOT_FILE.stat().st_mtime))
    hits = {}                       # preset name -> stats, only for presets that matched
    if not selections.empty:
        for name in sorted(selections["System"].unique()):
            hits[name] = preset_stats(name, presets[name], snapshot, snap_stamp)

    return {
        "stale_notes": stale_notes,
        "day": day, "workbook": Path(workbook), "matches": matches, "card": card,
        "selections": selections, "skipped": skipped, "presets": presets,
        "stats": hits, "unmatched": unmatched, "latest": latest,
        "nr_lto_count": len(nr_lto_names), "nr_lto_known": nr_lto_known,
    }


def split_name(name):
    """'FLT001 UK 5YO-7YO' -> ('FLT001', 'UK 5YO-7YO')."""
    code, _, rest = name.partition(" ")
    return code, rest


def preset_warnings(preset, claim_known=True):
    applied = selector.active_filters(preset)
    return sorted({note for field, note in UNVERIFIED.items()
                   if field in applied and not (field == "claim" and claim_known)})


def build_tables(res):
    """Flatten the run into one record per horse, each with its preset list."""
    matches, card, sel = res["matches"], res["card"], res["selections"]
    horses = []
    for idx, m in matches.iterrows():
        mine = sel[sel["index"] == idx] if not sel.empty else sel
        plist = []
        for _, s in mine.iterrows():
            code, desc = split_name(s["System"])
            st = res["stats"].get(s["System"], {})
            plist.append({
                "code": code, "name": s["System"], "desc": desc,
                "bsp": s["RequiredBSP"] or "any",
                "bets": st.get("bets"), "win_pct": st.get("win_pct"),
                "pl": st.get("pl"), "roi": st.get("roi"),
                "warn": preset_warnings(res["presets"][s["System"]], "Jockey" in matches)
                        + ([LTO_WARNING] if idx in res["stale_notes"]
                           and LTO_FILTERS & set(selector.active_filters(res["presets"][s["System"]])) else []),
            })
        plist.sort(key=lambda p: p["code"])
        c = card.loc[idx]
        horses.append({
            "time": m["Time"], "track": m["Track"], "horse": m["Horse"],
            "trainer": m["Trainer"], "owner": m["Owner"],
            "race": "{} · {}f · {} · {}".format(m.get("Class", ""), m["Dist"], m["Type"], m.get("Going", "") or "going n/a"),
            "age_sex": "{}{}".format(m["Age"], m["Sex"]),
            "runners": m["SoF"],
            "presets": plist,
            "stale": bool(c.get("history_stale", False)),
            "stale_note": res["stale_notes"].get(idx, ""),
            "hg_uncertain": not bool(c.get("headgear_certain", True)),
            "debut": bool(c.get("is_debutant", False)),
        })
    horses.sort(key=lambda h: (h["time"], h["track"], h["horse"]))
    return horses


def stat_keys(res):
    """Find the stat field names compute_stats really returns (for the page/Excel)."""
    for st in res["stats"].values():
        return list(st.keys())
    return []


# ------------------------------------------------------------------------ Excel

def write_excel(res, horses, path):
    rows, summary = [], []
    for h in horses:
        summary.append({
            "Time": h["time"], "Track": h["track"], "Horse": h["horse"], "Trainer": h["trainer"],
            "Owner": h["owner"], "Race": h["race"], "Data warning": h["stale_note"],
            "No. of presets": len(h["presets"]),
            "Preset codes": ", ".join(p["code"] for p in h["presets"]),
        })
        for p in h["presets"] or [None]:
            rows.append({
                "Time": h["time"], "Track": h["track"], "Horse": h["horse"], "Trainer": h["trainer"],
                "Owner": h["owner"], "Preset code": p["code"] if p else "",
                "Preset": p["desc"] if p else "(no presets)",
                "Required BSP (check at the off)": p["bsp"] if p else "",
                "Backtest bets": p["bets"] if p else None, "Win %": round(p["win_pct"], 1) if p else None,
                "BSP P&L (£1)": round(p["pl"], 2) if p else None, "BSP ROI %": round(p["roi"], 1) if p else None,
                "Data warning": h["stale_note"],
                "Not fully tested": "; ".join(p["warn"]) if p else "",
            })
    preset_rows = []
    for name, st in sorted(res["stats"].items()):
        code, desc = split_name(name)
        n = sum(1 for h in horses for p in h["presets"] if p["code"] == code)
        preset_rows.append({"Preset code": code, "Preset": desc, "Horses today": n,
                            "Required BSP": selector.describe_bsp(res["presets"][name]) or "any",
                            "Bets": st["bets"], "Races": st["races"], "Winners": st["winners"],
                            "Win %": round(st["win_pct"], 1), "BSP P&L (£1)": round(st["pl"], 2),
                            "BSP ROI %": round(st["roi"], 1)})
    with pd.ExcelWriter(path, engine="openpyxl") as xl:
        pd.DataFrame(summary).to_excel(xl, sheet_name="By horse", index=False)
        pd.DataFrame(rows).to_excel(xl, sheet_name="Horse x preset", index=False)
        pd.DataFrame(preset_rows).to_excel(xl, sheet_name="Presets matched", index=False)
        if not res["skipped"].empty:
            res["skipped"].to_excel(xl, sheet_name="Out of season", index=False)
        for ws in xl.book.worksheets:
            ws.freeze_panes = "A2"
            for col in ws.columns:
                width = max(len(str(c.value)) if c.value is not None else 0 for c in col[:200])
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 70)
    return path


# ------------------------------------------------------------------------- HTML

def fmt(v, nd=2, signed=False):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "–"
    if not isinstance(v, (int, float)):
        return str(v)
    return format(v, ("+,.%df" if signed else ",.%df") % nd)


def write_html(res, horses, xlsx_path, path):
    day = res["day"]
    e = html.escape
    xlsx_b64 = base64.b64encode(Path(xlsx_path).read_bytes()).decode()
    with_p = [h for h in horses if h["presets"]]
    all_codes = sorted({p["code"] for h in horses for p in h["presets"]})

    cards = []
    for h in horses:
        flags = ""
        if h["debut"]: flags += '<span class="flag">first run</span>'
        if h["stale"]: flags += '<span class="flag warn">{}</span>'.format(e(h["stale_note"] or "history may be stale"))
        if h["hg_uncertain"]: flags += '<span class="flag warn">headgear unclear</span>'
        if h["presets"]:
            body = "".join(
                '<div class="preset"><div class="pl"><span class="code">{c}</span>'
                '<span class="pdesc">{d}</span></div>'
                '<div class="pmeta"><span class="bsp">BSP must be: <b>{b}</b></span>'
                '<span>{bets} bets</span><span>{win}% win</span>'
                '<span class="{cls}">P&amp;L {pl}</span><span>ROI {roi}%</span>{w}</div></div>'.format(
                    c=e(p["code"]), d=e(p["desc"]), b=e(p["bsp"]),
                    bets=fmt(p["bets"], 0), win=fmt(p["win_pct"], 1),
                    cls="pos" if (p["pl"] or 0) > 0 else "neg", pl=fmt(p["pl"], 2, True),
                    roi=fmt(p["roi"], 1, True),
                    w="".join('<span class="flag warn">not fully tested: {}</span>'.format(e(x))
                              for x in p["warn"]))
                for p in h["presets"])
        else:
            body = '<div class="none">Qualifies for no saved preset</div>'
        cards.append(
            '<section class="horse {has}" data-search="{s}" data-codes="{codes}" data-name="{sn}" data-time="{st}" data-n="{np}">'
            '<header><div><span class="time">{t}</span> <span class="track">{tr}</span> '
            '<span class="hname">{n}</span>{f}</div>'
            '<div class="count">{k}</div></header>'
            '<div class="sub">{ag} · {race} · {nr} runners<br>T: {trn} &nbsp;|&nbsp; O: {own}</div>'
            '{body}</section>'.format(
                has="has" if h["presets"] else "no", t=e(h["time"]), tr=e(h["track"]), n=e(h["horse"]), f=flags,
                s=e((h["horse"] + " " + h["trainer"] + " " + h["owner"] + " " + h["track"]).lower()),
                codes=" ".join(p["code"] for p in h["presets"]),
                sn=e(h["horse"].lower()), st=e(h["time"] + " " + h["track"]), np=len(h["presets"]),
                k="{} preset{}".format(len(h["presets"]), "" if len(h["presets"]) == 1 else "s") if h["presets"] else "none",
                ag=e(h["age_sex"]), race=e(h["race"]), nr=e(str(h["runners"])),
                trn=e(h["trainer"]), own=e(h["owner"]), body=body))

    skipped = res["skipped"]
    skipped_html = ""
    if not skipped.empty:
        skipped_html = "<details><summary>{} presets out of season today</summary><p>{}</p></details>".format(
            len(skipped), e(", ".join(split_name(n)[0] + " (" + r + ")" for n, r in zip(skipped["System"], skipped["Reason"]))))
    unmatched_html = ""
    if not res["unmatched"].empty:
        unmatched_html = '<div class="alert">Not found on today\'s racecard (non-runner or name mismatch) — not checked: {}</div>'.format(
            e(", ".join("{} {} {}".format(r["Time"], r["Track"], r["Horse"]) for _, r in res["unmatched"].iterrows())))

    page = PAGE.format(
        title=e(day.strftime("%A %d %B %Y")), n_h=len(horses), n_w=len(with_p),
        n_p=len(all_codes), latest=e(str(res["latest"].date())) if res["latest"] is not None else "?",
        wb=e(res["workbook"].name), cards="\n".join(cards), skipped=skipped_html, unmatched=unmatched_html,
        b64=xlsx_b64, xname="{}_preset_matches.xlsx".format(day.date()),
        options="".join('<option>{}</option>'.format(e(c)) for c in all_codes),
        nrnote=("NR LTO list: {} horse(s)".format(res["nr_lto_count"]) if res["nr_lto_known"]
                else "NO NR LTO DATA - presets using it are not reliable"),
    )
    Path(path).write_text(page, encoding="utf-8")
    return path


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Preset matches – {title}</title>
<style>
 body{{font-family:"Segoe UI",Arial,sans-serif;margin:0;padding:24px;background:#f5f6f8;color:#1d2129}}
 h1{{font-size:21px;margin:0 0 2px}} .meta{{color:#6b7280;font-size:13px;margin-bottom:14px;line-height:1.6}}
 .bar{{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:12px 0 16px}}
 .bar input,.bar select{{padding:8px 10px;border:1px solid #cfd4dc;border-radius:6px;font-size:14px}}
 .bar #q{{min-width:260px}}
 .bar label{{display:inline-flex;align-items:center;gap:6px}} .bar label input{{margin:0}}
 a.btn{{background:#1a7f37;color:#fff;border-radius:6px;padding:9px 16px;font-size:14px;text-decoration:none;font-weight:600}}
 label{{font-size:13px}}
 .note{{background:#eef4ff;border-left:4px solid #1f6feb;padding:9px 12px;font-size:13px;margin-bottom:14px;line-height:1.5}}
 .alert{{background:#fff4d6;border-left:4px solid #bc4c00;padding:9px 12px;font-size:13px;margin-bottom:14px}}
 .horse{{background:#fff;border-radius:8px;box-shadow:0 1px 2px rgba(0,0,0,.08);padding:12px 16px;margin-bottom:12px}}
 .horse.no{{opacity:.65}}
 .horse header{{display:flex;justify-content:space-between;align-items:baseline;gap:12px}}
 .time{{font-weight:700;color:#1f6feb}} .track{{color:#4b5563}} .hname{{font-size:17px;font-weight:700;margin-left:6px}}
 .count{{font-weight:700;color:#1a7f37;white-space:nowrap}} .no .count{{color:#9ca3af}}
 .sub{{color:#6b7280;font-size:12px;margin:3px 0 8px;line-height:1.5}}
 .preset{{border-top:1px solid #eceef1;padding:7px 0}}
 .code{{display:inline-block;background:#1d2129;color:#fff;border-radius:4px;padding:1px 8px;font-size:12px;font-weight:700;margin-right:8px}}
 .pdesc{{font-size:13px}} .pmeta{{font-size:12px;color:#4b5563;margin-top:4px;display:flex;gap:16px;flex-wrap:wrap}}
 .bsp{{background:#fff4d6;border-radius:4px;padding:0 6px}} .pos{{color:#1a7f37;font-weight:600}} .neg{{color:#cf222e;font-weight:600}}
 .flag{{display:inline-block;background:#eef1f5;color:#4b5563;border-radius:3px;padding:0 6px;font-size:11px;margin-left:6px}}
 .flag.warn{{background:#fff4d6;color:#7a5b00}} .none{{color:#9ca3af;font-size:13px;font-style:italic}}
 details{{font-size:12px;color:#6b7280;margin-top:18px}}
</style></head><body>
<h1>Preset matches — {title}</h1>
<div class="meta">{n_w} of {n_h} horses in <b>{wb}</b> qualify for at least one saved S2 preset ({n_p} different presets).<br>
Database current to {latest} · {nrnote}</div>
<div class="note"><b>Betfair SP is not tested.</b> It doesn't exist until the race is off, so every preset is matched on
everything <i>except</i> BSP. The “BSP must be” figure on each line is that preset's stipulation — check the live price against it before betting.
Backtest figures use the preset's real BSP band and years, at its saved commission.</div>
{unmatched}
<div class="bar">
 <a class="btn" download="{xname}" href="data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64,{b64}">⬇ Download Excel</a>
 <input id="q" placeholder="Search horse, trainer, owner, track…">
 <select id="code"><option value="">All presets</option>{options}</select>
 <label>Sort by: <select id="sort"><option value="time">Race Time</option><option value="name">Horse</option><option value="n">No of Presets</option></select></label>
 <label><input type="checkbox" id="only" checked> Only horses with presets</label>
</div>
<div id="list">{cards}</div>
{skipped}
<script>
 const q=document.getElementById('q'),code=document.getElementById('code'),only=document.getElementById('only');
 function apply(){{const t=q.value.toLowerCase(),c=code.value;
  document.querySelectorAll('.horse').forEach(h=>{{
   const ok=(!t||h.dataset.search.includes(t))&&(!c||(' '+h.dataset.codes+' ').includes(' '+c+' '))&&(!only.checked||h.classList.contains('has'));
   h.style.display=ok?'':'none';}});}}
 const sortSel=document.getElementById('sort'),list=document.getElementById('list');
 function sortList(){{const k=sortSel.value,hs=[...list.querySelectorAll('.horse')];
  hs.sort((a,b)=>{{const byTime=a.dataset.time.localeCompare(b.dataset.time);
   if(k==='name')return a.dataset.name.localeCompare(b.dataset.name)||byTime;
   if(k==='n')return (b.dataset.n-a.dataset.n)||byTime;
   return byTime||a.dataset.name.localeCompare(b.dataset.name);}});
  hs.forEach(h=>list.appendChild(h));}}
 sortSel.addEventListener('input',sortList);
 [q,code,only].forEach(x=>x.addEventListener('input',apply));apply();
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", help="TO workbook (default: today's, found automatically)")
    ap.add_argument("--date", help="YYYY-MM-DD (default: from the file name, else today)")
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--card", help="saved racecard CSV instead of the live API (default for a past day: "
                                   "output/presets/<date>_card.csv if it exists)")
    a = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)s  %(message)s",
                        handlers=[logging.StreamHandler(),
                                  logging.FileHandler(PROJECT_ROOT / "to_filtered.log", encoding="utf-8")])
    day = pd.Timestamp(a.date) if a.date else (date_from_filename(a.file) if a.file else pd.Timestamp.today().normalize())
    wb = Path(a.file) if a.file else find_to_file(day)
    card = a.card
    if not card and day.normalize() != pd.Timestamp.today().normalize():
        saved = PRESET_DIR / "{}_card.csv".format(day.date())
        if saved.exists():
            card = str(saved)
        else:
            log.warning("Racecards come from the live API (today only) and no saved card exists for %s, "
                        "so most horses will not be found.", day.date())

    res = run(wb, day, card)
    horses = build_tables(res)
    stem = "{}_preset_matches".format(day.date())
    try:
        xlsx = write_excel(res, horses, PRESET_DIR / (stem + ".xlsx"))
    except PermissionError:
        # The earlier file is open in Excel and Windows locks it; write a new one.
        stem += "_" + dt.datetime.now().strftime("%H%M")
        log.warning("Earlier Excel file is open - writing %s instead", stem)
        xlsx = write_excel(res, horses, PRESET_DIR / (stem + ".xlsx"))
    page = write_html(res, horses, xlsx, PRESET_DIR / (stem + ".html"))
    n_w = sum(1 for h in horses if h["presets"])
    print("\n{} horses, {} with at least one preset.\nPage : {}\nExcel: {}".format(len(horses), n_w, page, xlsx))
    if not a.no_open:
        webbrowser.open(page.as_uri())


if __name__ == "__main__":
    main()
