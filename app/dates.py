"""Find the expiry date in text read off a food package.

Input is the OCR'd text, one string per printed line. Output is a ranked list of candidate dates: dates next to
"BEST BEFORE", "USE BY", "EXP" ... rank first, dates next to "MFG", "PACKED", "NSX" ... are labelled as made-on
and rank last. Numbers that could be either month/day or day/month (03/04/2027) give both readings, the preferred
order first. Month-only dates ("BB 12/2027", "MAR 2027") mean the end of that month.
"""
import calendar
import re
from datetime import date

MONTHS = {
    "JAN": 1, "JANUARY": 1, "FEB": 2, "FEBRUARY": 2, "MAR": 3, "MARCH": 3, "APR": 4, "APRIL": 4, "MAY": 5,
    "JUN": 6, "JUNE": 6, "JUL": 7, "JULY": 7, "AUG": 8, "AUGUST": 8, "SEP": 9, "SEPT": 9, "SEPTEMBER": 9,
    "OCT": 10, "OCTOBER": 10, "NOV": 11, "NOVEMBER": 11, "DEC": 12, "DECEMBER": 12,
    # French month names / abbreviations
    "JANV": 1, "JANVIER": 1,
    "FEV": 2, "FÉV": 2, "FEVR": 2, "FÉVR": 2, "FEVRIER": 2, "FÉVRIER": 2,
    "MARS": 3,
    "AVR": 4, "AVRIL": 4,
    "MAI": 5,
    "JUIN": 6,
    "JUIL": 7, "JUILLET": 7,
    "AOUT": 8, "AOÛT": 8,
    "SEPTEMBRE": 9,
    "OCTOBRE": 10,
    "NOVEMBRE": 11,
    "DÉC": 12, "DECEMBRE": 12, "DÉCEMBRE": 12,
    # Spanish month names / abbreviations
    "ENE": 1, "ENERO": 1,
    "FEBRERO": 2,
    "MARZO": 3,
    "ABR": 4, "ABRIL": 4,
    "MAYO": 5,
    "JUNIO": 6,
    "JULIO": 7,
    "AGO": 8, "AGOSTO": 8,
    "SEPTIEMBRE": 9, "SETIEMBRE": 9,
    "OCTUBRE": 10,
    "NOVIEMBRE": 11,
    "DIC": 12, "DICIEMBRE": 12,
    # German month names / abbreviations
    "JANUAR": 1,
    "FEBRUAR": 2,
    "MÄR": 3, "MÄRZ": 3, "MAERZ": 3, "MRZ": 3,
    "JUNI": 6,
    "JULI": 7,
    "OKT": 10, "OKTOBER": 10,
    "DEZ": 12, "DEZEMBER": 12,
}
MON = "(?:" + "|".join(sorted(MONTHS, key=len, reverse=True)) + ")"

EXPIRY_WORDS = re.compile(
    r"BEST\s*(?:BEFORE|BY|IF\s*USED\s*BY)|USE\s*(?:BY|BEFORE)|SELL\s*BY|ENJOY\s*BY|CONSUME\s*BY|FRESH\s*UNTIL|"
    r"\bEXP(?:IRY|IRES|IRATION|\.)?\b|\bEX\b|\bBBE?\b|\bBBD\b|\bBB/|\bHSD\b|\bMHD\b|\bDLC\b|\bDLUO\b|\bCAD\b|"
    r"(?:À|A)\s+CONSOMMER(?:\s+DE\s+(?:PRÉFÉRENCE|PREFERENCE))?\s+AVANT|"
    r"CONSUMIR(?:\s+PREFERENTEMENTE)?\s+ANTES\s+DE|"
    r"FECHA\s+DE\s+CADUCIDAD|\bCADUCA\b|"
    r"MINDESTENS\s+HALTBAR\s+BIS|"
    r"(?:ZU\s+)?VERBRAUCHEN\s+BIS"
)

MADE_WORDS = re.compile(
    r"\bMFG\b|\bMFD\b|MANUFACTURED|\bPROD(?:UCED|UCTION)?\b|\bPACKED\b|\bPKD\b|\bPACK(?:ED)?\s*ON\b|"
    r"\bNSX\b|\bMADE\s*ON\b|\bDOM\b|\bFAB\b|"
    r"\bFABRIQU[ÉE]\s+LE\b|"
    r"\bFECHA\s+DE\s+FABRICACI[ÓO]N\b|\bELABORADO\b|\bENVASADO\b|\bHERGESTELLT\b|\bABGEF[ÜU]LLT\b"
)

# OCR often reads digits as look-alike letters inside numbers ("2O27", "l2/03")
LOOKALIKE = str.maketrans({"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "|": "1", "S": "5", "B": "8", "Z": "2", "G": "6"})
LOOKALIKE_CHARS = set("OQDILSBZG|")


def _fix_token(tok):
    """Turn look-alike letters into digits, but only in tokens that are mostly digits already, and only letters
    that don't sit next to another letter ("2O27" -> "2027", but the "BB" in "BB12/03/27" stays)."""
    digits = sum(ch.isdigit() for ch in tok)
    if digits < 2 or digits * 2 < sum(ch.isalnum() for ch in tok):
        return tok
    out = list(tok)
    for i, ch in enumerate(tok):
        if ch in LOOKALIKE_CHARS:
            left = tok[i - 1] if i else ""
            right = tok[i + 1] if i + 1 < len(tok) else ""
            if not left.isalpha() and not right.isalpha():
                out[i] = ch.translate(LOOKALIKE)
    return "".join(out)


def _clean(line):
    line = line.upper().replace("，", ",").replace("：", ":")
    line = " ".join(_fix_token(t) for t in line.split())
    return re.sub(r"(?<!\d)(\d{1,2})(?:ST|ND|RD|TH)\b", r"\1", line)


def _year(y):
    y = int(y)
    return 2000 + y if y < 100 else y


def _ymd(y, m, d):
    try:
        return date(_year(y), int(m), int(d))
    except ValueError:
        return None


def _month_end(y, m):
    try:
        y, m = _year(y), int(m)
        return date(y, m, calendar.monthrange(y, m)[1])
    except ValueError:
        return None


# (regex, how to read a match) - checked in this order, and text used by one match isn't reused by later ones
_SEP = r"[./\-\s]"
PATTERNS = [
    # 2027-03-12, 2027.3.12, 2027/03/12
    (re.compile(rf"(?<!\d)(20\d\d)({_SEP}{{1,2}})(\d{{1,2}})\2(\d{{1,2}})(?!\d)"),
     lambda m: [(_ymd(m[1], m[3], m[4]), "day", None)]),
    # 2027 MAR 15, 2027MAR15, 2027-MAR-15
    (re.compile(rf"(?<!\d)(20\d\d){_SEP}*({MON})(?![A-Z])\.?{_SEP}*(\d{{1,2}})(?!\d)"),
     lambda m: [(_ymd(m[1], MONTHS[m[2]], m[3]), "day", None)]),
    # 12 MAR 2027, 12MAR27, 12-MAR-2027
    (re.compile(rf"(?<!\d)(\d{{1,2}}){_SEP}*({MON})(?![A-Z])\.?,?{_SEP}*(\d{{4}}|\d{{2}})(?!\d)"),
     lambda m: [(_ymd(m[3], MONTHS[m[2]], m[1]), "day", None)]),
    # MAR 12 2027, MAR 12, 2027
    (re.compile(rf"\b({MON})\.?{_SEP}*(\d{{1,2}}),?{_SEP}+(\d{{4}}|\d{{2}})(?!\d)"),
     lambda m: [(_ymd(m[3], MONTHS[m[1]], m[2]), "day", None)]),
    # 12/03/2027, 03.12.27 - day/month or month/day, both are offered
    (re.compile(r"(?<![\d/.\-])(\d{1,2})([./\-\s])(\d{1,2})\2(\d{4}|\d{2})(?![\d/.\-])"),
     lambda m: [(_ymd(m[4], m[3], m[1]), "day", "DMY"), (_ymd(m[4], m[1], m[3]), "day", "MDY")]),
    # 20270312
    (re.compile(r"(?<!\d)(20[2-4]\d)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)"),
     lambda m: [(_ymd(m[1], m[2], m[3]), "day", None)]),
    # MAR 2027, MAR 27, MAR/27
    (re.compile(rf"\b({MON})\.?{_SEP}*(\d{{4}}|\d{{2}})(?!\d)"),
     lambda m: [(_month_end(m[2], MONTHS[m[1]]), "month", None)]),
    # 12/2027, 2027/12, 12/27 (month and year)
    (re.compile(r"(?<![\d/.\-])(20\d\d)[./\-](\d{1,2})(?![\d/.\-])"),
     lambda m: [(_month_end(m[1], m[2]), "month", None)]),
    (re.compile(r"(?<![\d/.\-])(\d{1,2})[./\-](\d{4}|\d{2})(?![\d/.\-])"),
     lambda m: [(_month_end(m[2], m[1]), "month", None)]),
]


def find_dates(lines, today=None, order="MDY", limit=5):
    """lines: OCR text lines (top to bottom). Returns candidates, best first:
    {"date": "2027-03-12", "text": "BEST BEFORE 12/03/2027", "label": "expiry"|"made"|"", "precision": "day"|"month",
     "order": "DMY"|"MDY"|None}"""
    today = today or date.today()
    order = "DMY" if order == "DMY" else "MDY"
    lo, hi = date(today.year - 2, 1, 1), date(today.year + 15, 12, 31)
    clean = [_clean(t) for t in lines]
    found = {}
    for i, line in enumerate(clean):
        # the line above only labels this one if it's just a label ("BEST BEFORE"), not a date of its own
        prev = clean[i - 1] if i else ""
        if any(rx.search(prev) for rx, _ in PATTERNS):
            prev = ""
        rest = line
        for rx, read in PATTERNS:
            for m in list(rx.finditer(rest)):
                label = _label(rest[: m.start()], prev)
                readings = [r for r in read(m) if r[0] and lo <= r[0] <= hi]
                for d, precision, how in readings:
                    score = {"expiry": 3.0, "": 1.0, "made": -2.0}[label]
                    score += 0.5 if precision == "day" else 0
                    score += 0.4 if how in (None, order) or len(readings) == 1 else 0
                    score += 0.8 if d >= today else 0
                    key = d.isoformat()
                    if key not in found or found[key]["_score"] < score:
                        found[key] = {"date": key, "text": lines[i].strip(), "label": label, "precision": precision,
                                      "order": how if len(readings) > 1 else None, "_score": score}
                rest = rest[: m.start()] + " " * (m.end() - m.start()) + rest[m.end():]
    # best score first; on a tie the later date (of two unlabelled dates, the later is more likely the expiry)
    ranked = sorted(found.values(), key=lambda c: (-c["_score"], -date.fromisoformat(c["date"]).toordinal()))
    return [{k: v for k, v in c.items() if k != "_score"} for c in ranked[:limit]]


def _last(rx, text):
    pos = -1
    for m in rx.finditer(text):
        pos = m.start()
    return pos


def _label(before, prev):
    """What a date is: the nearest keyword before it on its line, else the last keyword on the line above."""
    for text in (before, prev):
        e, m = _last(EXPIRY_WORDS, text), _last(MADE_WORDS, text)
        if e >= 0 or m >= 0:
            return "expiry" if e > m else "made"
    return ""
