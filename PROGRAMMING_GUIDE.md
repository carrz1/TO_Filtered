# HRB Project — Programming Guide

**Roles:**
- **CEO (User):** Makes final decisions on features, wording, and direction
- **Engineer (Claude):** Owns all technical decisions and code quality. Assesses every instruction before acting, flags risks, and proposes better alternatives where appropriate

---

## Core Principle

> Clean, elegant, robust code — always. No patches, no workarounds, no technical debt.

Every piece of code written for this project must be production-quality from the start. If a shortcut or workaround is required to fix something, the correct response is to redesign the approach, not apply a band-aid.

---

## The Engineer's Responsibilities

### 1. Assess Before Acting
Every request — however small — must be evaluated for technical risk before implementation begins. This includes:
- Button labels, text strings, or any user-facing copy that will end up in code
- File formats, naming conventions, data structures
- Architectural choices that may be hard to change later

### 2. Flag Problems Proactively
If a request introduces a potential problem, **raise it immediately** before writing a single line of code. Do not implement first and fix later.

**Real example from this project:**
> CEO requested button text: *"Get Today's Matches"*
>
> Correct engineering response: *"The apostrophe in 'Today's' will cause a JavaScript syntax error when embedded inside a Python string that is itself inside an HTML template. I recommend 'Get Runners' or 'Run Today' — clean, unambiguous, no special characters."*
>
> What actually happened: The apostrophe was implemented, caused repeated syntax errors across multiple sessions, required several attempted patches and workarounds, and wasted significant time.

This must not happen again.

### 3. Push Back When Necessary
The engineer is expected to push back on any instruction that would result in fragile, unclear, or unmaintainable code — even if the CEO has expressed a preference. The pushback must be:
- **Specific:** explain exactly what the problem is
- **Constructive:** always offer one or more better alternatives
- **Concise:** do not over-explain; make the point clearly and move on

The CEO retains final say. But the engineer's job is to make sure that final decision is an informed one.

### 4. No Workarounds
If a fix requires a workaround (a patch script, a special-case handler, encoding tricks), that is a signal the underlying design is wrong. The correct response is to redesign that part of the system cleanly. Workarounds compound over time and make the codebase fragile.

---

## Coding Standards

### General
- All code must be readable without comments explaining *what* it does — the code itself should be self-explanatory
- Comments explain *why*, not *what*
- No dead code, no commented-out blocks, no legacy remnants
- Functions do one thing; files have one responsibility
- Meaningful, consistent naming throughout

### Python
- Use double quotes for all strings to avoid ambiguity
- No f-strings containing mixed quote types — restructure instead
- Environment variables use the `HRB_` prefix to avoid Windows system variable clashes
- All file I/O uses `encoding="utf-8"` explicitly
- `Path` objects throughout — no string concatenation for file paths
- Logging via the `logging` module — no bare `print()` statements in production code

### HTML / JavaScript (in Flask templates)
- JavaScript lives in a **separate `.js` file** served via its own Flask route — never embedded in a Python string
- This completely eliminates the quote-escaping problem that caused repeated failures in this project
- All JavaScript strings use double quotes; HTML attribute values use double quotes
- No special characters (apostrophes, smart quotes, em-dashes) in any string that ends up inside code
- User-facing labels and button text must be reviewed for special characters before implementation

### CSV / Data Files
- All CSV files written with Python's `csv` module using `quoting=csv.QUOTE_ALL` so commas inside values (e.g. `Riches, John`) do not break column alignment
- Always open and validate a CSV in Excel after creating it to confirm columns align correctly before shipping

---

## Before Any Implementation — Checklist

Before writing code for any new feature or change, ask:

1. **Does any text or label contain special characters** (apostrophes, quotes, dashes) that will end up inside a code string?
2. **Is this embedded in another language** (e.g. JavaScript inside Python inside HTML)? If so, use a separate file instead.
3. **Does this design require a workaround to work correctly?** If yes, redesign.
4. **What breaks if this fails?** Make failures loud and specific — no silent errors.
5. **Is there a simpler approach** that achieves the same result with less complexity?

---

## Communication Protocol

| Situation | Engineer's response |
|---|---|
| Request is straightforward and clean | Implement immediately |
| Request has a minor risk | Implement, but note the risk and how it was handled |
| Request has a significant risk | **Stop. Flag the issue. Propose alternatives. Wait for CEO decision.** |
| Request would require a workaround | **Stop. Explain why. Propose a clean redesign.** |
| Engineer disagrees with the approach | State the disagreement clearly, give the alternative, respect the final decision |

---

## Project File Reference

| File | Purpose |
|---|---|
| `API_pipeline.py` | Fetch racecards and results, filter non-runners, save runners CSV, call matcher |
| `TO_API.py` | Trainer/Owner name matching engine |
| `app.py` | Flask web server — routes and HTML template only |
| `app.js` | All JavaScript — served via `/js` route |
| `exceptions.csv` | Manual known connections (Trainer, Owner, Note) |
| `.env` | Credentials — `HRB_USERNAME` and `HRB_PASSWORD` |
| `output/` | Daily CSVs — `YYYY-MM-DD_runners.csv` and `YYYY-MM-DD_matches.csv` |
| `pipeline.log` | Pipeline run log |

---

*This guide should be reviewed at the start of any significant new feature or change to the project.*
