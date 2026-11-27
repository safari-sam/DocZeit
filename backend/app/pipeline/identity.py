import re
from datetime import date

NAME = re.compile(r"^[ \t]*(?i:Patient(?:in|/in)?[ \t]*:?[ \t]*|Pat\.[ \t]*:?[ \t]*|Herr(?:n)?[ \t]+|Frau[ \t]+)([A-ZÄÖÜ][^\n;:]+)", re.M)
DOB = re.compile(r"(?:geb\.?|geboren\s+am|Geburtsdatum)\s*:?\s*(\d{1,2})[./-](\d{1,2})[./-](\d{4})", re.I)


def name_key(value):
    return sorted(re.findall(r"[^\W\d_]+", value.casefold(), re.UNICODE))


def check_identity(text: str, patient: dict):
    names = []
    for match in NAME.finditer(text):
        name = re.split(r"\bgeb\.?|\bgeboren\b|\bGeburtsdatum\b|\d", match.group(1), maxsplit=1, flags=re.I)[0].strip(" ,.-")
        name = re.sub(r"^(Herrn?|Frau)\s+", "", name, flags=re.I)
        if len(name_key(name)) >= 2:
            names.append(name)
    dates = []
    for match in DOB.finditer(text):
        try:
            dates.append(date(int(match[3]), int(match[2]), int(match[1])).isoformat())
        except ValueError:
            pass
    # Also recognize the exact expected name even if the letter has no salutation label.
    if not names and re.search(r"\b" + re.escape(patient['name']) + r"\b", text, re.I):
        names.append(patient['name'])
    mismatch = any(name_key(name) != name_key(patient['name']) for name in names) or any(dob != patient['birthDate'] for dob in dates)
    state = "mismatch" if mismatch else "match" if names and dates else "not_found"
    found = "\n".join(names + [match.group(0) for match in DOB.finditer(text)]) or None
    flags = ["block:identity_mismatch"] if state == "mismatch" else ["warn:identity_not_found"] if state == "not_found" else []
    return state, found, flags, names
