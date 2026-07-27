"""Translate Racing API headgear codes into subset_2's headgear vocabulary.

The API emits lowercase component codes ("p", "tb", "ht"); the database stores
canonical combination strings ("CkPc", "Blnk TT", "Hood TT"). Ten of the saved
systems filter on headgear, so a wrong translation silently changes what they
select.

The combination table is derived by parsing the database's own values rather
than hand-written, so it cannot drift from what is actually stored. Codes that
do not parse are reported rather than guessed at -- a horse whose headgear
cannot be established is not the same as a horse wearing none.
"""

import logging

log = logging.getLogger(__name__)

# Longest token wins, so "es" resolves as eyeshield rather than as "e" followed
# by an unknown "s".
API_TOKENS = {
    "es": "Eye",
    "b":  "Blnk",
    "h":  "Hood",
    "v":  "Vsor",
    "p":  "CkPc",
    "e":  "Eye",
    "t":  "TT",
}

_MAX_TOKEN = max(len(token) for token in API_TOKENS)
_IGNORED = set("/ 0123456789")

# How each canonical database string decomposes. "H+B" is the one combination
# whose written form does not contain its parts' names.
DB_COMPONENT_NAMES = {
    "Blnk": "Blnk",
    "Hood": "Hood",
    "Vsor": "Vsor",
    "CkPc": "CkPc",
    "Eye":  "Eye",
    "TT":   "TT",
}


def _decompose(db_value):
    if db_value == "NONE":
        return frozenset()
    parts = set()
    remainder = db_value
    if "H+B" in remainder:
        parts.update({"Hood", "Blnk"})
        remainder = remainder.replace("H+B", "")
    for token in remainder.split():
        if token in DB_COMPONENT_NAMES:
            parts.add(token)
    return frozenset(parts)


def build_combination_table(db_headgear_values):
    """Map a component set to the canonical string the database uses for it."""
    table = {}
    for value in db_headgear_values:
        table[_decompose(value)] = value
    return table


def translate(api_code, combination_table):
    """Return (db_headgear_value, is_certain).

    Whatever can be read is read: an unrecognised fragment downgrades the result
    to uncertain rather than discarding the runner, since these are rare enough
    to settle by eye. Callers surface the uncertainty so it is never mistaken
    for a confirmed reading.
    """
    code = (api_code or "").strip().lower()
    if not code:
        return "NONE", True

    components = set()
    unknown = []
    position = 0
    while position < len(code):
        if code[position] in _IGNORED:
            position += 1
            continue
        for length in range(min(_MAX_TOKEN, len(code) - position), 0, -1):
            token = code[position:position + length]
            if token in API_TOKENS:
                components.add(API_TOKENS[token])
                position += length
                break
        else:
            unknown.append(code[position])
            position += 1

    resolved = combination_table.get(frozenset(components))
    if resolved is None:
        log.warning("Headgear %r parsed to %s, which has no database equivalent",
                    api_code, sorted(components) or "nothing")
        return None, False
    if unknown:
        log.warning("Headgear %r read as %r, ignoring unrecognised %r - verify by eye",
                    api_code, resolved, "".join(unknown))
        return resolved, False
    return resolved, True
