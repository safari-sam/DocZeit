import re
from datetime import date


class Masker:
    def __init__(self, patient: dict, extra_names=()):
        self.patient = patient
        self.names = [patient['name'], *extra_names]
        self.reverse: dict[str, str] = {}

    def mask(self, text: str):
        def replace(pattern, tag, flags=re.I, guard=None):
            nonlocal text
            def token(match):
                if guard is not None and not guard(match):
                    return match.group(0)
                key = f"[{tag}_{len(self.reverse) + 1}]"
                self.reverse[key] = match.group(0)
                return key
            text = re.sub(pattern, token, text, flags=flags)

        replace(r"\b[A-Z]\d{9}\b", "INSURANCE_NO")
        replace(r"[\w.%+-]+@[\w.-]+\.[^\W\d_]{2,}\b", "EMAIL")
        # Telephone labels also cover short, unseparated local numbers.
        replace(r"\b(?:Telefon|Tel\.?|Fax|Mobil)\s*:?\s*\+?[\d ()/.-]{5,}\d", "PHONE")
        replace(r"(?<!\w)(?:\+\d{1,3}[ ()/.-]*|\(0\d{2,5}\)[ /.-]*|0\d{2,5}[ /.-]*)(?:\d[ ()/.-]*){3,}\d", "PHONE")
        replace(r"\b[^\W\d_][\wäöüÄÖÜß.-]*(?:straße|strasse|str\.|weg|platz|allee|gasse|ring)\s+\d+[a-z]?(?:\s*[-/]\s*\d+)?\b", "ADDRESS")
        def postal_context(match):
            prefix = text[text.rfind('\n', 0, match.start()) + 1:match.start()].strip()
            return not prefix or '[ADDRESS_' in prefix
        # A five-digit dose followed by a unit is not a postal address.
        replace(r"\b\d{5}[ \t]+(?!(?:mg|g|ml|IE|I\.E\.|Einheiten|mmol|Leukozyten|Thrombozyten)\b)[^\W\d_]+(?:[ -][^\W\d_]+){0,2}\b", "ADDRESS", guard=postal_context)
        dob = date.fromisoformat(self.patient['birthDate'])
        months = ['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember']
        # Mask other patients' explicitly labelled birth dates too, without masking other dates.
        replace(r"\b(?:geb\.?|geboren\s+am|Geburtsdatum)\s*:?\s*\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b", "BIRTH_DATE")
        replace(rf"\b(?:0?{dob.day}[./-]0?{dob.month}[./-](?:{dob.year}|{str(dob.year)[2:]})|{dob.isoformat()}|0?{dob.day}\.\s*{months[dob.month-1]}\s+{dob.year})\b", "BIRTH_DATE")
        for name in self.names:
            for part in sorted(set(re.findall(r"[^\W\d_]+", name)), key=len, reverse=True):
                replace(r"\b" + re.escape(part) + r"\b", "PATIENT_NAME")
        return text

    def restore(self, text: str | None):
        if text is None:
            return None
        return re.sub(r"\[[A-Z_]+_\d+\]", lambda match: self.reverse.get(match[0], match[0]), text)
